"""Restart / stop / start intervals of deploys. Health History shows them as action cards."""

import datetime
import threading
from typing import Protocol

from peewee import fn
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.serviceapi.backend.repo.db import DB
from src.allgreen.serviceapi.backend.repo.schema import DeployActionEventM
from src.allgreen.serviceapi.backend.utc import as_utc_naive, utc_now

RETENTION = datetime.timedelta(days=90)
_PRUNE_EVERY = datetime.timedelta(hours=1)
_ORPHAN_AFTER = datetime.timedelta(hours=1)

ACTION_STATUS_RUNNING = "running"
ACTION_STATUS_DONE = "done"
ACTION_STATUS_FAILED = "failed"


class DeployActionRepo(Protocol):

    def begin(self, service: str, category: str, name: str, action: str, actor: str, reason: str,
              machine_ip: str, systemd_name: str, env: str, details: str = "",
              started_at: datetime.datetime = None) -> int:
        ...

    def finish(self, id: int, status: str, error: str = "", details: str = "",
               finished_at: datetime.datetime = None):
        ...

    def insert_finished(self, service: str, category: str, name: str, action: str, status: str, actor: str,
                        reason: str, machine_ip: str, systemd_name: str, env: str, error: str, details: str,
                        started_at: datetime.datetime, finished_at: datetime.datetime) -> int:
        ...

    def latest_running(self, systemd_name: str, action: str) -> int | None:
        ...

    def events(self, service: str, category: str, machines: bool,
               window_start: datetime.datetime, observed_end: datetime.datetime) -> list[dict]:
        ...

    def list_rows(self, window_start: datetime.datetime,
                  observed_end: datetime.datetime) -> list[tuple[str, str]]:
        """Distinct (service, category) of actions overlapping [window_start, observed_end)."""
        ...


def _row(row: DeployActionEventM) -> dict:
    return {
        "id": row.id,
        "service": row.service or "",
        "category": row.category or "",
        "name": row.name or "",
        "action": row.action,
        "status": row.status,
        "actor": row.actor or "",
        "reason": row.reason or "",
        "error": row.error or "",
        "details": row.details or "",
        "machine_ip": row.machine_ip or "",
        "systemd_name": row.systemd_name or "",
        "env": row.env or "",
        "started_at": as_utc_naive(row.started_at),
        "finished_at": as_utc_naive(row.finished_at),
    }


def _overlapping(window_start: datetime.datetime, observed_end: datetime.datetime):
    return (
        (DeployActionEventM.started_at < observed_end) &
        (DeployActionEventM.finished_at.is_null() | (DeployActionEventM.finished_at > window_start))
    )


@bean
class DeployActionRepoImpl(DeployActionRepo):
    db: DB

    def init(self, **kwargs):
        self._prune_lock = threading.Lock()
        self._pruned_at = None

    def begin(self, service: str, category: str, name: str, action: str, actor: str, reason: str,
              machine_ip: str, systemd_name: str, env: str, details: str = "",
              started_at: datetime.datetime = None) -> int:
        started_at = as_utc_naive(started_at) or utc_now()
        id = DeployActionEventM.insert(
            service=service or "",
            category=category or "",
            name=name or "",
            action=action,
            status=ACTION_STATUS_RUNNING,
            actor=actor or "",
            reason=reason or "",
            details=details or "",
            machine_ip=machine_ip or "",
            systemd_name=systemd_name or "",
            env=env or "",
            started_at=started_at,
        ).execute()
        self._prune(started_at)
        return id

    def finish(self, id: int, status: str, error: str = "", details: str = "",
               finished_at: datetime.datetime = None):
        values = {
            DeployActionEventM.status: status,
            DeployActionEventM.finished_at: as_utc_naive(finished_at) or utc_now(),
            DeployActionEventM.error: error or "",
        }
        if details:
            values[DeployActionEventM.details] = details
        DeployActionEventM.update(values).where(DeployActionEventM.id == id).execute()

    def insert_finished(self, service: str, category: str, name: str, action: str, status: str, actor: str,
                        reason: str, machine_ip: str, systemd_name: str, env: str, error: str, details: str,
                        started_at: datetime.datetime, finished_at: datetime.datetime) -> int:
        finished_at = as_utc_naive(finished_at) or utc_now()
        return DeployActionEventM.insert(
            service=service or "",
            category=category or "",
            name=name or "",
            action=action,
            status=status,
            actor=actor or "",
            reason=reason or "",
            error=error or "",
            details=details or "",
            machine_ip=machine_ip or "",
            systemd_name=systemd_name or "",
            env=env or "",
            started_at=as_utc_naive(started_at) or finished_at,
            finished_at=finished_at,
        ).execute()

    def latest_running(self, systemd_name: str, action: str) -> int | None:
        row = (
            DeployActionEventM
            .select(DeployActionEventM.id)
            .where((DeployActionEventM.systemd_name == (systemd_name or "")) &
                   (DeployActionEventM.action == action) &
                   (DeployActionEventM.status == ACTION_STATUS_RUNNING))
            .order_by(DeployActionEventM.started_at.desc(), DeployActionEventM.id.desc())
            .first()
        )
        return row.id if row else None

    def events(self, service: str, category: str, machines: bool,
               window_start: datetime.datetime, observed_end: datetime.datetime) -> list[dict]:
        if machines:
            return []
        match = fn.LOWER(DeployActionEventM.service) == (service or "").strip().lower()
        category = (category or "").strip().lower()
        if category:
            match = match & (fn.LOWER(DeployActionEventM.category) == category)
        query = (
            DeployActionEventM
            .select()
            .where(match & _overlapping(window_start, observed_end))
            .order_by(DeployActionEventM.started_at, DeployActionEventM.id)
        )
        return [_row(row) for row in query]

    def list_rows(self, window_start: datetime.datetime,
                  observed_end: datetime.datetime) -> list[tuple[str, str]]:
        query = (
            DeployActionEventM
            .select(DeployActionEventM.service, DeployActionEventM.category)
            .where((DeployActionEventM.service != "") & _overlapping(window_start, observed_end))
            .distinct()
        )
        return [(row.service or "", row.category or "") for row in query]

    def _prune(self, now: datetime.datetime):
        with self._prune_lock:
            if self._pruned_at is not None and now - self._pruned_at < _PRUNE_EVERY:
                return
            self._pruned_at = now
        DeployActionEventM.delete().where(DeployActionEventM.started_at < now - RETENTION).execute()
        # Agent calls end within minutes; a row still running after an hour lost its result (process restart).
        DeployActionEventM.update({
            DeployActionEventM.status: ACTION_STATUS_FAILED,
            DeployActionEventM.finished_at: DeployActionEventM.started_at,
            DeployActionEventM.error: "No result was recorded; the action was interrupted",
        }).where(
            (DeployActionEventM.status == ACTION_STATUS_RUNNING) &
            (DeployActionEventM.started_at < now - _ORPHAN_AFTER)
        ).execute()
