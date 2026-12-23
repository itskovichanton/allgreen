"""Health History of every service and the Machines row for a 24 hour UTC window. adminapi adds it to the daily report."""

import datetime
from typing import Callable, Iterable, Protocol

from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.serviceapi.backend.health_journal import build_actions, build_journal
from src.allgreen.serviceapi.backend.repo.deploy_action import DeployActionRepo
from src.allgreen.serviceapi.backend.repo.health_status import HealthStatusRepo
from src.allgreen.serviceapi.backend.usecase.checklist_window import _Auth, check_s2s, parse_started_at, window_bounds
from src.allgreen.serviceapi.backend.utc import iso_z

KIND_SERVICE = "service"
KIND_MACHINES = "machines"
MACHINES_TITLE = "Machines"
_JOURNAL_KEYS = ("ok_seconds", "warning_seconds", "error_seconds", "unknown_seconds", "segments", "problems")


class HealthWindowUseCase(Protocol):

    def window(self, started_at: str | None, authorization: str | None = None) -> dict:
        ...


def row_keys(*sources: Iterable[tuple[str, str]]) -> list[tuple[str, str]]:
    """(service, category) pairs, one per lowercased service + category, sorted like the board.

    The service keeps its first stored spelling; the category is lowercased as in the UI row key.
    """
    found: dict[tuple[str, str], tuple[str, str]] = {}
    for source in sources:
        for service, category in source or []:
            service = str(service or "").strip()
            category = str(category or "").strip().lower()
            if not service:
                continue
            found.setdefault((service.lower(), category), (service, category))
    return [found[key] for key in sorted(found)]


def build_row(kind: str, service: str, category: str, events: list[dict], action_rows: list[dict],
              start: datetime.datetime, end: datetime.datetime) -> dict:
    """The report is built at ``end``, so the whole window is observed."""
    journal = build_journal(events, start, end, end)
    machines = kind == KIND_MACHINES
    return {
        "kind": kind,
        "service": "" if machines else service,
        "category": "" if machines else category,
        "title": MACHINES_TITLE if machines else service,
        **{key: journal[key] for key in _JOURNAL_KEYS},
        "actions": [] if machines else build_actions(action_rows, start, end),
    }


def has_content(row: dict) -> bool:
    """A card whose last event before the window is 'gone' leaves a bar of No data only."""
    return bool(row["ok_seconds"] or row["warning_seconds"] or row["error_seconds"] or row["actions"])


def collect(keys: list[tuple[str, str]], with_machines: bool,
            load_events: Callable[[str, str, bool], list[dict]],
            load_actions: Callable[[str, str], list[dict]],
            start: datetime.datetime, end: datetime.datetime, logger=None) -> dict:
    rows = []
    for service, category in keys:
        events = load_events(service, category, False)
        try:
            action_rows = load_actions(service, category)
        except Exception:
            action_rows = []
            if logger is not None:
                logger.exception("deploy actions of %s were not loaded", service)
        row = build_row(KIND_SERVICE, service, category, events, action_rows, start, end)
        if has_content(row):
            rows.append(row)
    if with_machines:
        row = build_row(KIND_MACHINES, "", "", load_events("", "", True), [], start, end)
        if has_content(row):
            rows.append(row)
    return {
        "window_start": iso_z(start),
        "window_end": iso_z(end),
        "rows": rows,
    }


@bean(auth=("auth", _Auth, _Auth()))
class HealthWindowUseCaseImpl(HealthWindowUseCase):
    health_status_repo: HealthStatusRepo
    deploy_action_repo: DeployActionRepo
    logger_service: LoggerService

    def init(self, **kwargs):
        self._logger = self.logger_service.get_file_logger("health-history")

    def window(self, started_at: str | None, authorization: str | None = None) -> dict:
        check_s2s(self.auth, authorization)
        start, end = window_bounds(parse_started_at(started_at))
        try:
            action_keys = self.deploy_action_repo.list_rows(start, end)
        except Exception:
            self._logger.exception("deploy action rows were not listed")
            action_keys = []
        keys = row_keys(self.health_status_repo.list_rows(end), action_keys)
        return collect(
            keys,
            self.health_status_repo.has_machine_events(end),
            lambda service, category, machines: self.health_status_repo.events(service, category, machines,
                                                                               start, end),
            lambda service, category: self.deploy_action_repo.events(service, category, False, start, end),
            start, end, self._logger,
        )
