"""Stores every restart / stop / start as an interval for Health History."""

import threading
from typing import Protocol

from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.serviceapi.backend.entity.common import Deploy, Machine
from src.allgreen.serviceapi.backend.repo.deploy_action import (
    ACTION_STATUS_DONE, ACTION_STATUS_FAILED, DeployActionRepo,
)
from src.allgreen.serviceapi.backend.deploy_action_kinds import (
    DEPLOY_ACTION_EVENTS, DEPLOY_ACTION_STATUS_FAILED, DEPLOY_ACTION_STATUS_STARTED,
)
from src.allgreen.serviceapi.backend.utc import utc_now
from src.allgreen.serviceapi.common.events import add_event

UNKNOWN_ACTOR = "unknown"
_MAX_DETAIL = 1000


def catalog_name_from_unit(unit: str) -> str:
    """allgreen__name_inn__env_prod__... -> inn. Empty when the unit has no name_ part."""
    text = (unit or "").strip()
    if text.endswith(".service"):
        text = text[:-len(".service")]
    if text.lower().startswith("allgreen__"):
        text = text[len("allgreen__"):]
    for part in text.split("__"):
        if part.lower().startswith("name_") and len(part) > 5:
            return part[5:]
    return ""


def _clean(value) -> str:
    return str(value or "").strip()


def _machine_of(deploy, machine) -> Machine | None:
    if isinstance(machine, Machine):
        return machine
    found = getattr(deploy, "machine", None)
    if isinstance(found, Machine):
        return found
    return None


def _machine_ip(deploy, machine) -> str:
    if isinstance(machine, str):
        return machine.strip()
    found = _machine_of(deploy, machine)
    if found is not None:
        return _clean(found.ip)
    raw = getattr(deploy, "machine", None)
    return raw.strip() if isinstance(raw, str) else ""


def _agent_text(result) -> str:
    if result is None or result == "":
        return ""
    if isinstance(result, dict):
        return ", ".join(f"{key}={value}" for key, value in result.items())
    return str(result)


def action_fields(deploy: Deploy, machine) -> dict:
    unit = _clean(getattr(deploy, "systemd_name", None))
    name = _clean(getattr(deploy, "name", None))
    found = _machine_of(deploy, machine)
    env = _clean(getattr(deploy, "env", None)) or _clean(getattr(found, "env", None))
    return {
        "service": name or catalog_name_from_unit(unit) or unit,
        "category": _clean(getattr(found, "category", None)),
        "name": name or catalog_name_from_unit(unit) or unit,
        "machine_ip": _machine_ip(deploy, machine),
        "systemd_name": unit,
        "env": env.lower(),
    }


def action_details(fields: dict, machine, result=None, note: str = "", err=None) -> str:
    found = machine if isinstance(machine, Machine) else None
    host = fields.get("machine_ip") or ""
    machine_name = _clean(getattr(found, "name", None))
    if host and machine_name:
        host = f"{host} ({machine_name})"
    lines = []
    if fields.get("systemd_name"):
        lines.append(f"Unit: {fields['systemd_name']}")
    if host:
        lines.append(f"Machine: {host}")
    if fields.get("env"):
        lines.append(f"Env: {fields['env']}")
    agent = _agent_text(result)
    if agent:
        lines.append(f"Agent: {agent}")
    if note:
        lines.append(f"Note: {note}")
    if err is not None:
        lines.append(f"Error: {err}")
    text = "\n".join(lines)
    return text[:_MAX_DETAIL]


def default_reason(action: str, reason) -> str:
    return _clean(reason) or f"Manual {action}"


class DeployActionRecorder(Protocol):

    def on_deploy_action(self, deploy: Deploy, action: str, machine, status: str, **kwargs):
        ...


@bean
class DeployActionRecorderImpl(DeployActionRecorder):
    repo: DeployActionRepo
    logger_service: LoggerService

    def init(self, **kwargs):
        self._lock = threading.Lock()
        self._open: dict[str, int] = {}
        self._closed: set[str] = set()
        self._logger = self.logger_service.get_file_logger("deploy-actions")
        for event in DEPLOY_ACTION_EVENTS.values():
            add_event(self.on_deploy_action, event)

    def on_deploy_action(self, deploy: Deploy, action: str, machine, status: str, actor=None, reason=None,
                         action_id=None, err=None, result=None, note="", **_):
        try:
            with self._lock:
                self._record(deploy, action, machine, status, actor, reason, action_id, err, result, note)
        except Exception:
            self._logger.exception("deploy action %s of %s was not stored", action,
                                   getattr(deploy, "systemd_name", None))

    def _record(self, deploy, action, machine, status, actor, reason, action_id, err, result, note):
        fields = action_fields(deploy, machine)
        actor = _clean(actor) or UNKNOWN_ACTOR
        reason = default_reason(action, reason)
        now = utc_now()
        if status == DEPLOY_ACTION_STATUS_STARTED:
            if action_id and action_id in self._closed:
                self._closed.discard(action_id)
                return
            id = self.repo.begin(action=action, actor=actor, reason=reason,
                                 details=action_details(fields, machine), started_at=now, **fields)
            if action_id:
                self._open[action_id] = id
            return

        final = ACTION_STATUS_FAILED if status == DEPLOY_ACTION_STATUS_FAILED else ACTION_STATUS_DONE
        error = str(err) if err is not None and final == ACTION_STATUS_FAILED else ""
        details = action_details(fields, machine, result=result, note=note, err=err if error else None)
        if action_id:
            id = self._open.pop(action_id, None)
        else:
            id = self.repo.latest_running(fields["systemd_name"], action)
        if id is not None:
            self.repo.finish(id, final, error=error, details=details, finished_at=now)
            return
        self.repo.insert_finished(action=action, status=final, actor=actor, reason=reason, error=error,
                                  details=details, started_at=now, finished_at=now, **fields)
        if action_id:
            # The "started" event of this action is still on its way.
            self._closed.add(action_id)
