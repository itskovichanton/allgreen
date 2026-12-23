"""Health card status changes. The day journal is rebuilt from these rows."""

import datetime
import threading
from typing import Protocol

from peewee import fn
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.serviceapi.backend.repo.db import DB
from src.allgreen.serviceapi.backend.repo.schema import HealthStatusEventM
from src.allgreen.serviceapi.backend.utc import as_utc_naive, utc_now

RETENTION = datetime.timedelta(days=90)
_PRUNE_EVERY = datetime.timedelta(hours=1)


class HealthStatusRepo(Protocol):

    def record(self, card_key: str, service: str, category: str, name: str, checker: str,
               machine_ip: str, status: str, message: str, at: datetime.datetime = None):
        ...

    def last_statuses(self) -> dict[str, str]:
        ...

    def events(self, service: str, category: str, machines: bool,
               window_start: datetime.datetime, observed_end: datetime.datetime) -> list[dict]:
        ...

    def list_rows(self, window_end: datetime.datetime) -> list[tuple[str, str]]:
        """Distinct (service, category) of service cards with any event before ``window_end``."""
        ...

    def has_machine_events(self, window_end: datetime.datetime) -> bool:
        ...


def _row(row: HealthStatusEventM) -> dict:
    return {
        "id": row.id,
        "card_key": row.card_key,
        "service": row.service or "",
        "category": row.category or "",
        "name": row.name or "",
        "checker": row.checker or "",
        "machine_ip": row.machine_ip or "",
        "status": row.status,
        "message": row.message or "",
        "at": as_utc_naive(row.at),
    }


@bean
class HealthStatusRepoImpl(HealthStatusRepo):
    db: DB

    def init(self, **kwargs):
        self._prune_lock = threading.Lock()
        self._pruned_at = None

    def record(self, card_key: str, service: str, category: str, name: str, checker: str,
               machine_ip: str, status: str, message: str, at: datetime.datetime = None):
        at = as_utc_naive(at) or utc_now()
        HealthStatusEventM.insert(
            card_key=card_key,
            service=service or "",
            category=category or "",
            name=name or "",
            checker=checker or "",
            machine_ip=machine_ip or "",
            status=status,
            message=message or "",
            at=at,
        ).execute()
        self._prune(at)

    def last_statuses(self) -> dict[str, str]:
        query = (
            HealthStatusEventM
            .select(HealthStatusEventM.card_key, HealthStatusEventM.status)
            .distinct([HealthStatusEventM.card_key])
            .order_by(HealthStatusEventM.card_key, HealthStatusEventM.at.desc(), HealthStatusEventM.id.desc())
        )
        return {row.card_key: row.status for row in query}

    def events(self, service: str, category: str, machines: bool,
               window_start: datetime.datetime, observed_end: datetime.datetime) -> list[dict]:
        match = self._match(service, category, machines)
        inside = (
            HealthStatusEventM
            .select()
            .where(match & (HealthStatusEventM.at >= window_start) & (HealthStatusEventM.at < observed_end))
        )
        carry_in = (
            HealthStatusEventM
            .select()
            .where(match & (HealthStatusEventM.at < window_start))
            .distinct([HealthStatusEventM.card_key])
            .order_by(HealthStatusEventM.card_key, HealthStatusEventM.at.desc(), HealthStatusEventM.id.desc())
        )
        rows = [_row(row) for row in carry_in] + [_row(row) for row in inside]
        rows.sort(key=lambda row: (row["at"], row["id"]))
        return rows

    def list_rows(self, window_end: datetime.datetime) -> list[tuple[str, str]]:
        query = (
            HealthStatusEventM
            .select(HealthStatusEventM.service, HealthStatusEventM.category)
            .where((HealthStatusEventM.service != "") & (HealthStatusEventM.at < window_end))
            .distinct()
        )
        return [(row.service or "", row.category or "") for row in query]

    def has_machine_events(self, window_end: datetime.datetime) -> bool:
        return (
            HealthStatusEventM
            .select(HealthStatusEventM.id)
            .where((HealthStatusEventM.service == "") & (HealthStatusEventM.at < window_end))
            .exists()
        )

    @staticmethod
    def _match(service: str, category: str, machines: bool):
        if machines:
            match = HealthStatusEventM.service == ""
        else:
            match = fn.LOWER(HealthStatusEventM.service) == (service or "").strip().lower()
        category = (category or "").strip().lower()
        if category:
            match = match & (fn.LOWER(HealthStatusEventM.category) == category)
        return match

    def _prune(self, now: datetime.datetime):
        with self._prune_lock:
            if self._pruned_at is not None and now - self._pruned_at < _PRUNE_EVERY:
                return
            self._pruned_at = now
        HealthStatusEventM.delete().where(HealthStatusEventM.at < now - RETENTION).execute()
