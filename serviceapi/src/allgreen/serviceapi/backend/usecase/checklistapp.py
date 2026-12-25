import datetime
import json
import threading
import time
from zoneinfo import ZoneInfo
from collections import defaultdict
from dataclasses import dataclass
from time import sleep

from fastcore.parallel import threaded
from src.allgreen.apis.common.hc.backend.hc import HealthCheckUsecase
from src.allgreen.jwt import JWT
from src.mybootstrap_core_itskovichanton.utils import (
    repeat, silent_catch, threaded as background, trim_string, md5, trim_string_in_middle,
)
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException, ERR_REASON_ACCESS_DENIED, ERR_REASON_VALIDATION
from src.allgreen.apis.alerts.alerts import Alerts, Alert

from src.allgreen.serviceapi.backend.apis.paas import PaaS
from src.mybootstrap_core_itskovichanton.logger import LoggerService

from src.allgreen.serviceapi.backend.health_journal import (
    STATUS_GONE, build_actions, build_journal, card_status, day_window, observed_end_for,
)
from src.allgreen.serviceapi.backend.repo.checklist_history import ChecklistHistoryRepo
from src.allgreen.serviceapi.backend.repo.deploy_action import DeployActionRepo
from src.allgreen.serviceapi.backend.repo.health_status import HealthStatusRepo
from src.allgreen.serviceapi.backend.repo.healthcheck import HealthcheckRepo
from src.allgreen.serviceapi.backend.utc import iso_z, utc_now
from src.allgreen.serviceapi.backend.entity.common import (
    Machine, MachineInfo, MemoryVolume, HealthcheckResult, Deploy, healthchecks_enabled,
)
from src.allgreen.serviceapi.backend.repo.machine import MachineRepo
from src.allgreen.serviceapi.backend.usecase.healthcheck_settings import HealthcheckSettings
from src.allgreen.serviceapi.backend.usecase.logger_cards import (
    is_logger_idle_checker, live_logger_checkers, logger_idle_card_name, logger_idle_checker,
    logger_idle_problems, without_logger_idle,
)
from src.allgreen.serviceapi.backend.usecase.list_deploys import ListDeploysUseCase
from src.allgreen.serviceapi.common.events import EVENT_MACHINE_HEALTHCHECK_BAD, \
    EVENT_MACHINE_HEALTHCHECK_FIXED, add_event, EVENT_MACHINE_DISK_OVER_USED, EVENT_MACHINE_RAM_OVER_USED, \
    EVENT_MACHINE_CPU_OVER_USED, \
    EVENT_MACHINE_UNAVAILABLE, EVENT_MACHINE_HEALTHCHECK_UPDATED, EVENT_DEPLOY_HEALTHCHECK_WARNING, \
    EVENT_DEPLOY_HEALTHCHECK_WARNING_FIXED, EVENT_DEPLOY_HEALTHCHECK_BAD, EVENT_DEPLOY_HEALTHCHECK_FIXED, \
    EVENT_DEPLOY_HEALTHCHECK_COMPLETED, \
    EVENT_DEPLOY_HEALTHCHECK_NORMAL, EVENT_DEPLOY_ERRORS_RECEIVED, EVENT_SENTRY_EVENT


def _sentry_notice(data) -> tuple[str, str] | None:
    if not isinstance(data, dict):
        return None
    project = data.get("project") or data.get("project_slug") or ""
    event = data.get("event") if isinstance(data.get("event"), dict) else {}
    payload = data.get("data") if isinstance(data.get("data"), dict) else {}
    issue = payload.get("issue") if isinstance(payload.get("issue"), dict) else payload
    if isinstance(project, dict):
        project = project.get("slug") or project.get("name") or ""
    if not project and isinstance(issue, dict) and isinstance(issue.get("project"), dict):
        project = issue["project"].get("slug") or issue["project"].get("name") or ""
    project = str(project or "").strip()
    if not project:
        return None
    title = ""
    culprit = ""
    if isinstance(event, dict):
        title = event.get("title") or event.get("message") or ""
        culprit = event.get("culprit") or ""
    if not title and isinstance(issue, dict):
        title = issue.get("title") or ""
        culprit = culprit or issue.get("culprit") or ""
    text = str(title or data.get("message") or "New event")
    if culprit:
        text = f"{text}\n{culprit}"
    return project, text[:1500]


def norm(s):
    return s.encode('utf-8').decode('unicode_escape')


def _trim(a):
    return trim_string_in_middle(a, limit_left=100, limit_right=200)


def _get_error_details(data):
    try:
        data.pop("t")
        data.get("request").pop("request_headers")
        data.get("response").pop("response_headers")
    except:
        ...
    try:
        return json.dumps(data, ensure_ascii=True)
    except:
        return str(data)


def _retrieve_err_msg(a):
    try:
        message = a.get("message")
        if message:
            for s in ("Exception", "Error"):
                index = message.rfind(s)
                if index >= 0:
                    return message[2 + len(s) + index:]
        response = a.get("response")
        if response:
            body = response.get("body")
            if body:
                if isinstance(body, str):
                    body = json.loads(body)
                err = body.get("error")
                if err:
                    return err.get("message")
    except:
        ...
    return str(a)


def _get_machine_msg(machine: Machine):
    return f"""Disk = {int(100 * machine.info.disk.used_perc()) if machine.info.disk else "?"}%, RAM = {int(100 * machine.info.ram.used_perc()) if machine.info.ram else "?"}%, CPU = {int(100 * machine.info.cpu.used_perc()) if machine.info.cpu else "?"}%"""


def warn(msg):
    return f"warning:{str(msg)}"


def _as_utc(value: datetime.datetime) -> datetime.datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=datetime.timezone.utc)
    return value.astimezone(datetime.timezone.utc)


_STATUS_MARK = {
    "error": "❌",
    "overdue": "⏰",
}
# Overdue is computed when the board is read. A visit must not be what starts that read.
_CHECKLIST_WATCH_SEC = 30
_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _catalog_service_name(unit: str, display: str) -> str:
    """Catalog name for a checklist group. Duty is stored on that name, not on the unit."""
    text = (unit or "").strip()
    if text.endswith(".service"):
        text = text[:-len(".service")]
    body = text[len("allgreen__"):] if text.lower().startswith("allgreen__") else text
    for part in body.split("__"):
        if part.lower().startswith("name_") and len(part) > 5:
            return part[5:]
    short = (display or "").strip()
    if short and short != (unit or "").strip():
        return short
    return (unit or short).strip()


def _zone(name: str):
    text = (name or "").strip()
    if not text:
        return datetime.datetime.now().astimezone().tzinfo or datetime.timezone.utc
    try:
        return ZoneInfo(text)
    except Exception:
        return datetime.timezone.utc


def _parse_moment(value) -> datetime.datetime | None:
    text = str(value or "").strip()
    if "T" not in text:
        return None
    try:
        moment = datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=datetime.timezone.utc)
    return moment


def _clock(value, zone: str) -> str:
    moment = _parse_moment(value)
    if moment is None:
        text = str(value or "").strip()
        parts = text.split(":")
        if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
            return f"{int(parts[0]):02d}:{int(parts[1]):02d}"
        return text
    local = moment.astimezone(_zone(zone))
    clock = local.strftime("%H:%M")
    today = datetime.datetime.now(_zone(zone)).date()
    if local.date() == today:
        return clock
    month = _MONTHS[local.month - 1]
    return f"{local.day} {month} {clock}"


def _expected_label(step: dict, zone: str) -> str:
    instant = _clock(step.get("expected_at"), zone)
    if "T" in str(step.get("expected_at") or ""):
        return instant
    kind = str(step.get("kind") or "")
    schedule = str(step.get("schedule") or "")
    if kind == "interval" or not schedule:
        try:
            hours = float(step.get("gap_hours") or 0)
        except (TypeError, ValueError):
            hours = 0
        if hours >= 1:
            rounded = round(hours, 1)
            text = str(int(rounded)) if rounded == int(rounded) else str(rounded)
            return f"every {text} h"
        if hours > 0:
            minutes = round(hours * 60)
            if minutes >= 1:
                return f"every {minutes} min"
            return f"every {max(1, round(hours * 3600))} s"
        return instant
    clock = instant or "—"
    if schedule == "week":
        index = int(step.get("due_weekday") or 0)
        day = _WEEKDAYS[index] if 0 <= index < 7 else ""
        return f"{day} {clock}".strip()
    if schedule == "month":
        return f"day {int(step.get('due_day') or 1)} {clock}"
    if schedule == "cron":
        return str(step.get("cron") or "cron")
    if schedule == "year":
        month = int(step.get("due_month") or 1)
        name = _MONTHS[month - 1] if 1 <= month <= 12 else ""
        return f"{name} {int(step.get('due_day') or 1)} {clock}".strip()
    return clock


def _moment_notice(group: dict, card: dict, step: dict, service: str) -> tuple[str, str]:
    """Subject and body for one moment. The body follows the checklist card columns."""
    status = str(step.get("status") or "").strip()
    word = status[:1].upper() + status[1:] if status else "Problem"
    subject = f"{_STATUS_MARK.get(status, '⚠️')} {word}"
    zone = str(group.get("timezone") or "")
    title = str(card.get("title") or "Checklist")
    action = str(step.get("action") or step.get("name") or "step").strip()
    lines = [
        f"🔧 Service: {service}",
        f"📋 Checklist: {title}",
        "",
        f"▶️ Action: {action}",
    ]
    description = str(group.get("description") or "").strip()
    if description and description.lower() != service.lower():
        if len(description) > 180:
            description = description[:180].rstrip() + "…"
        lines.insert(1, f"📝 About: {description}")
    result = str(step.get("result") or "").strip()
    if result:
        lines.append("")
        lines.append(f"💬 Result: {result}")
    expected = _expected_label(step, zone)
    if expected and expected != "—":
        lines.append(f"🎯 Expected: {expected}")
    actual = _clock(step.get("actual_at"), zone)
    if actual:
        lines.append(f"🕐 Actual: {actual}")
    schedule = str(step.get("schedule") or "").strip()
    schedule_word = {
        "day": "every day",
        "week": "every week",
        "month": "every month",
        "year": "every year",
        "cron": str(step.get("cron") or "cron"),
    }.get(schedule, schedule)
    if schedule_word:
        lines.append("")
        lines.append(f"🔁 Schedule: {schedule_word}")
    tolerance = step.get("late_tolerance_min")
    if tolerance not in (None, "", 0):
        lines.append(f"⏳ Late tolerance: {tolerance} min")
    return subject, "\n".join(lines)


@dataclass
class Item:
    id: int | str
    name: str
    message: str
    category: str
    hasError: bool = False
    hasWarning: bool = False
    service: str = ""
    env: str = ""
    machine_ip: str = ""
    checker: str = ""
    unit: str = ""
    ttl: datetime.timedelta = None
    updatedAt: datetime.datetime = None
    createdAt: datetime.datetime = None
    card_key: str = ""


def _unit_short_name(unit: str) -> str:
    text = (unit or "").strip()
    if text.endswith(".service"):
        text = text[: -len(".service")]
    if text.startswith("allgreen__"):
        text = text[len("allgreen__"):]
    for part in text.split("__"):
        if part.startswith("name_"):
            return part[len("name_"):]
    return ""


def _paused_services(units) -> set[str]:
    paused = set()
    for unit in units or []:
        text = (unit or "").strip()
        if not text:
            continue
        paused.add(text.lower())
        short = _unit_short_name(text).lower()
        if short:
            paused.add(short)
    return paused


def _service_paused(item: Item, paused: set[str]) -> bool:
    service = (item.service or "").strip().lower()
    return bool(service) and service in paused


def _checklist_paused(card: dict, paused: set[str]) -> bool:
    if not isinstance(card, dict):
        return False
    keys = (
        str(card.get("service_name") or "").strip().lower(),
        str(card.get("service") or "").strip().lower(),
    )
    return any(key and key in paused for key in keys)


def _mentions_ignored(item: Item, ignored: set[str]) -> bool:
    stored = (getattr(item, "machine_ip", None) or "").strip()
    if stored:
        return stored in ignored
    blob = f"{item.name or ''}\n{item.message or ''}"
    folded = blob.upper()
    for ip in ignored:
        if not ip:
            continue
        if f"Machine: {ip}" in blob or f"MACHINE {ip}" in folded:
            return True
    return False


symptoms_desc = {
    EVENT_MACHINE_RAM_OVER_USED: "low on RAM",
    EVENT_MACHINE_DISK_OVER_USED: "disk almost full",
    EVENT_MACHINE_CPU_OVER_USED: "high CPU load",
    EVENT_MACHINE_UNAVAILABLE: "unavailable!",
}

checker_desc = {
    "_db_stats_warning": "DB",
    "_server_stats_warning": "HTTP responses",
    "_outcoming_requests_stats_warning": "Outgoing HTTP requests",
    "_check_db": "DB",
    "_outcoming_requests_stats": "Outgoing HTTP requests",
    "_check_redis": "redis",
    "_server_stats": "HTTP responses",
    "_important_moments": "Important events",
    "_cert_expiration": "Certificate expiration",
}

categories = {
    "ru": "RU",
    "kg": "KG",
    "kz": "KZ",
    "az": "AZ",
}


def _get_symptoms_desc(symptoms):
    return ", ".join([symptoms_desc.get(s) or s for s in symptoms])


def _get_checker_desc(checker):
    return checker_desc.get(checker) or checker


def _get_category(category):
    return categories.get(category) or category


def _clean_env(value) -> str:
    return (value or "").strip().lower()


def _deploy_env(deploy: Deploy) -> str:
    env = _clean_env(getattr(deploy, "env", None))
    if env:
        return env
    machine = getattr(deploy, "machine", None)
    return _clean_env(getattr(machine, "env", None))


def _machine_envs(machines) -> list[str]:
    return sorted({
        (getattr(machine, "env", None) or "").strip().lower()
        for machine in machines or []
        if healthchecks_enabled(machine) and (getattr(machine, "env", None) or "").strip()
    })


def _checklist_matches_items(card: dict, items) -> bool:
    """A checklist stays on the board when a visible health card still names that service."""
    if not isinstance(card, dict):
        return False
    unit = str(card.get("service_name") or "").strip()
    service = str(card.get("service") or "").strip().lower()
    for item in items or []:
        item_unit = (getattr(item, "unit", None) or "").strip()
        item_service = (getattr(item, "service", None) or "").strip().lower()
        if unit and item_unit and item_unit == unit:
            return True
        if service and item_service and item_service == service:
            return True
        if unit and "__name_" in unit:
            try:
                parsed = unit.split("__name_")[1].split("__")[0].strip().lower()
            except IndexError:
                parsed = ""
            if parsed and item_service == parsed:
                return True
    return False


@bean(paas_host="paas.url")
class CheckListAppBackendUseCase:
    paas_admin: PaaS
    jwt: JWT
    alerts: Alerts
    list_deploys_uc: ListDeploysUseCase
    checklist_history: ChecklistHistoryRepo
    machine_repo: MachineRepo
    healthcheck_repo: HealthcheckRepo
    healthcheck_settings: HealthcheckSettings
    health_status_repo: HealthStatusRepo
    deploy_action_repo: DeployActionRepo
    logger_service: LoggerService
    hc: HealthCheckUsecase

    def login(self, kwargs):
        return self.paas_admin.login(**kwargs)

    def get_list(self, auth=None) -> dict:
        errors_only = False
        if isinstance(auth, dict):
            errors_only = bool(auth.get("errors_only"))
        self._validate_auth(auth)
        items = list(self._items.values())
        ignored = {machine.ip for machine in self.machine_repo.list() if not healthchecks_enabled(machine)}
        if ignored:
            items = [item for item in items if not _mentions_ignored(item, ignored)]
        paused = _paused_services(self.healthcheck_repo.get_disabled_deploys())
        if paused:
            items = [item for item in items if not _service_paused(item, paused)]
        if not self.healthcheck_settings.logger_idle_enabled():
            items = [item for item in items if not is_logger_idle_checker(getattr(item, "checker", "") or "")]
        visible = items
        if errors_only:
            items = [item for item in items if item.hasError or item.hasWarning]
        checklists = self._visible_checklists(visible, paused, ignored)
        self._tell_checklist_problems(checklists)
        return {
            "items": items,
            "checklists": checklists,
            "envs": _machine_envs(self.machine_repo.list()),
            "muted_checks": self.healthcheck_settings.muted_view(),
            "now": iso_z(utc_now()),
        }

    def history(self, auth=None) -> list[dict]:
        self._validate_auth(auth)
        raw = auth.get("day") if isinstance(auth, dict) else None
        try:
            day = datetime.date.fromisoformat(str(raw or ""))
        except ValueError:
            raise CoreException(message="Day must be YYYY-MM-DD", reason=ERR_REASON_VALIDATION) from None
        return self._with_late_tolerance(self._with_service_descriptions(self.checklist_history.for_day(day)))

    def service_history(self, auth=None) -> dict:
        """Status journal of one service (or the Machines row) for a calendar day in ``tz``."""
        self._validate_auth(auth)
        args = auth if isinstance(auth, dict) else {}
        try:
            day = datetime.date.fromisoformat(str(args.get("day") or ""))
        except ValueError:
            raise CoreException(message="Day must be YYYY-MM-DD", reason=ERR_REASON_VALIDATION) from None
        tz = str(args.get("tz") or "").strip()
        try:
            zone = ZoneInfo(tz) if tz else None
        except Exception:
            zone = None
        if zone is None:
            raise CoreException(message="Timezone must be an IANA name, e.g. Asia/Bangkok",
                                reason=ERR_REASON_VALIDATION)
        service = str(args.get("service") or "").strip()
        category = str(args.get("category") or "").strip()
        machines = str(args.get("kind") or "").strip().lower() == "machines"
        if not machines and not service:
            raise CoreException(message="Service is required", reason=ERR_REASON_VALIDATION)
        window_start, window_end = day_window(day, zone)
        observed_end = observed_end_for(window_start, window_end, utc_now())
        events = []
        action_rows = []
        if observed_end > window_start:
            events = self.health_status_repo.events(service, category, machines, window_start, observed_end)
            try:
                action_rows = self.deploy_action_repo.events(service, category, machines, window_start, observed_end)
            except Exception:
                self._logger.exception("deploy actions of %s were not loaded", service)
        journal = build_journal(events, window_start, window_end, observed_end)
        actions = build_actions(action_rows, window_start, observed_end)
        return {"day": day.isoformat(), "tz": tz, **journal, "actions": actions}

    def _visible_checklists(self, visible, paused: set[str], ignored: set[str]) -> list[dict]:
        """Today's checklist board, with the same pauses and hidden machines as the health list."""
        checklists = self._with_late_tolerance(self._with_service_descriptions(self.checklist_history.current()))
        if paused:
            checklists = [card for card in checklists if not _checklist_paused(card, paused)]
        if ignored:
            checklists = [card for card in checklists if _checklist_matches_items(card, visible)]
        return checklists

    def _board_for_duty(self) -> list[dict]:
        """The live board the duty watch reads. No browser session is required."""
        items = list(self._items.values())
        ignored = {machine.ip for machine in self.machine_repo.list() if not healthchecks_enabled(machine)}
        if ignored:
            items = [item for item in items if not _mentions_ignored(item, ignored)]
        paused = _paused_services(self.healthcheck_repo.get_disabled_deploys())
        if paused:
            items = [item for item in items if not _service_paused(item, paused)]
        if not self.healthcheck_settings.logger_idle_enabled():
            items = [item for item in items if not is_logger_idle_checker(getattr(item, "checker", "") or "")]
        return self._visible_checklists(items, paused, ignored)

    def _with_service_descriptions(self, groups: list[dict]) -> list[dict]:
        """Attach catalog description from adminapi when the name matches a service."""
        if not groups:
            return groups
        by_key: dict[str, str] = {}
        try:
            for service in self.paas_admin.list_services() or []:
                description = (getattr(service, "description", None) or "").strip()
                if not description:
                    continue
                for raw in (
                    getattr(service, "name", None),
                    getattr(service, "deploy_name", None),
                    getattr(service, "title", None),
                ):
                    key = (raw or "").strip().lower()
                    if key and key not in by_key:
                        by_key[key] = description
        except Exception:
            return groups
        for group in groups:
            if group.get("description"):
                continue
            for raw in (group.get("service"), group.get("service_name")):
                text = (raw or "").strip()
                if not text:
                    continue
                found = by_key.get(text.lower())
                if not found and "__name_" in text:
                    # systemd unit: allgreen__name_example__env_...
                    try:
                        found = by_key.get(text.split("__name_")[1].split("__")[0].lower())
                    except IndexError:
                        found = None
                if found:
                    group["description"] = found
                    break
            else:
                group.setdefault("description", "")
        return groups

    def _with_late_tolerance(self, groups: list[dict]) -> list[dict]:
        for group in groups:
            minutes = self.healthcheck_settings.limit_for(
                [group.get("service"), group.get("service_name")],
                "checklist_late_tolerance_min",
            )
            group["late_tolerance_min"] = minutes
        return groups

    def _validate_auth(self, auth):
        header = auth.get("auth") if isinstance(auth, dict) else auth
        token = (header or "").removeprefix("Bearer ").strip()
        if not token:
            raise CoreException(message="Access denied", reason=ERR_REASON_ACCESS_DENIED)
        self.paas_admin.validate_jwt_token(token)

    def _push(self, a: Item):

        now = datetime.datetime.now(datetime.timezone.utc)
        for x, y in list(self._items.items()):
            if y.ttl and y.createdAt and now - _as_utc(y.createdAt) > y.ttl:
                self._drop_item(x)

        a.card_key = str(a.id)
        a.name = a.name.upper()
        if not isinstance(a, int):
            a.id = hash(a.id)
        now = datetime.datetime.now(datetime.timezone.utc)
        if not a.createdAt:
            a.createdAt = now
        from_last_updated_at = now - _as_utc(a.updatedAt or now)
        old = self._items.get(a.id)
        a.updatedAt = now
        self._items[a.id] = a
        self._record_status(a, card_status(a.hasError, a.hasWarning))
        if ((not (old and old.hasError)) and a.hasError) or from_last_updated_at.seconds > 300:
            self._on_new_error(a)

    def _drop_item(self, key):
        item = self._items.pop(key, None)
        if item is not None:
            self._record_status(item, STATUS_GONE)

    def _record_status(self, item: Item, status: str):
        """Store a status change of one card. A failure here must never break a health check."""
        try:
            with self._status_lock:
                if self._last_status is None:
                    self._last_status = self.health_status_repo.last_statuses()
                key = item.card_key or str(item.id)
                if self._last_status.get(key) == status:
                    return
                self.health_status_repo.record(
                    card_key=key,
                    service=item.service or "",
                    category=item.category or "",
                    name=item.name or "",
                    checker=item.checker or "",
                    machine_ip=item.machine_ip or "",
                    status=status,
                    message=item.message or "",
                    at=utc_now(),
                )
                self._last_status[key] = status
        except Exception:
            logger = getattr(self, "_logger", None)
            if logger is not None:
                logger.exception("health status event for %s was not stored", item.card_key or item.id)

    def machines_for_service(self, name: str) -> list[str]:
        key = (name or "").strip().lower()
        if not key:
            return []
        ips = []
        for item in getattr(self, "_items", {}).values():
            service = (getattr(item, "service", None) or "").strip().lower()
            ip = (getattr(item, "machine_ip", None) or "").strip()
            if service != key or not ip or ip in ips:
                continue
            ips.append(ip)
        return ips

    def _tell_checklist_problems(self, groups: list[dict]):
        """Tell the service's duty officer about a moment that is no longer waiting or success.

        One message per step and status. The same status is not sent again. A status
        that returns to waiting or success can be sent the next time it leaves those two.
        """
        snapshot = list(groups or [])
        threading.Thread(
            target=self._tell_checklist_problems_now,
            args=(snapshot,),
            daemon=True,
            name="checklist-duty",
        ).start()

    def _tell_checklist_problems_now(self, groups: list[dict]):
        lock = getattr(self, "_checklist_lock", None)
        if lock is None:
            lock = self._checklist_lock = threading.Lock()
        with lock:
            self._tell_checklist_problems_locked(groups)

    def _tell_checklist_problems_locked(self, groups: list[dict]):
        seen = getattr(self, "_checklist_told", set())
        retry_at = getattr(self, "_checklist_retry", {})
        now = time.monotonic()
        current = set()
        fresh = []
        for group in groups or []:
            unit = str(group.get("service_name") or "").strip()
            label = str(group.get("service") or unit).strip()
            service = _catalog_service_name(unit, label)
            for card in group.get("checklists") or []:
                for step in card.get("steps") or []:
                    status = str(step.get("status") or "").strip()
                    if not status or status in ("waiting", "success"):
                        continue
                    ips = self.machines_for_service(service) or self.machines_for_service(label)
                    if not service and not ips:
                        continue
                    name = str(step.get("name") or "step")
                    key = f"{service}|{card.get('id')}|{name}|{status}"
                    current.add(key)
                    if key in seen or retry_at.get(key, 0) > now:
                        continue
                    subject, text = _moment_notice(group, card, step, label)
                    fresh.append((key, service, ips, subject, text))
        told = seen & current
        retry_at = {key: at for key, at in retry_at.items() if key in current and at > now}
        for key, service, ips, subject, text in fresh[:8]:
            try:
                delivered = self.paas_admin.notify_service_duty(
                    service, subject, text, ips, take={"key": f"checklist:{key}"},
                )
            except Exception:
                retry_at[key] = now + 300
                continue
            if delivered is False:
                # A miss must not sit at the front of the queue forever.
                retry_at[key] = now + 300
                continue
            told.add(key)
        self._checklist_told = told
        self._checklist_retry = retry_at

    def _check_checklist_watch(self):
        if self._checklist_watch_error and not self._checklist_watch_ok:
            return False, self._checklist_watch_error
        ok = self._checklist_watch_ok or "never yet"
        err = self._checklist_watch_error or "none"
        return True, f"last successful run: {ok}; error: {err}"

    @background
    @repeat(interval=_CHECKLIST_WATCH_SEC)
    @silent_catch
    def _watch_checklist_problems(self):
        """Read the live board and tell duty, whether or not anyone has the UI open."""
        try:
            self._tell_checklist_problems_now(self._board_for_duty())
        except Exception as ex:
            self._checklist_watch_error = str(ex)
            logger = getattr(self, "_logger", None)
            if logger is not None:
                logger.exception("checklist duty watch failed")
            return
        self._checklist_watch_ok = datetime.datetime.now().isoformat(timespec="seconds")
        self._checklist_watch_error = None

    def _on_sentry_event(self, data):
        parsed = _sentry_notice(data)
        if parsed is None:
            return
        project, text = parsed
        key = f"{project}|{text[:180]}"
        now = datetime.datetime.now()
        told = getattr(self, "_sentry_told", {})
        last = told.get(key)
        if last is not None and (now - last).total_seconds() < 300:
            return
        ips = self.machines_for_service(project)
        if not project and not ips:
            return
        told[key] = now
        self._sentry_told = told
        try:
            self.paas_admin.notify_service_duty(project, f"Sentry: {project}", text, ips)
        except Exception:
            pass

    def _on_new_error(self, item: Item):
        """A new error card was stored. Notification stays in the list itself."""
        return

    def _deploy_card_id(self, deploy: Deploy) -> str:
        return f"deploy-healthcheck:{deploy.systemd_name}-hc"

    def _publish_deploy_card(self, deploy: Deploy, healthcheck_result: HealthcheckResult):
        """Rewrite the health card from the latest result. Alerts stay on the 10-minute gate."""
        failed = bool(healthcheck_result.get_fails())
        card_id = self._deploy_card_id(deploy)
        if not failed and hash(card_id) not in self._items:
            return
        shown = without_logger_idle(healthcheck_result.result)
        self._push(
            Item(category=deploy.machine.category, name=f"⚙️ {deploy.name}",
                 service=deploy.name or "",
                 env=_deploy_env(deploy),
                 machine_ip=deploy.machine.ip or "",
                 unit=deploy.systemd_name or "",
                 hasError=failed,
                 message=f"{json.dumps(shown)}\n\nMachine: {deploy.machine.ip} ({deploy.machine.name})",
                 id=card_id),
        )

    def _on_deploy_healthcheck_completed(self, healthcheck_result: HealthcheckResult, deploy: Deploy):
        self._publish_deploy_card(deploy, healthcheck_result)
        self._drop_stale_logger_cards(deploy, healthcheck_result)
        self._drop_stale_warning_cards(deploy, healthcheck_result)

    def _drop_stale_warning_cards(self, deploy: Deploy, healthcheck_result: HealthcheckResult):
        """A warning card uses its own checker name, so a later healthy check must remove it."""
        live = set()
        try:
            live = {
                str(row.get("checker") or "").strip()
                for row in (healthcheck_result.get_warnings() or [])
                if isinstance(row, dict)
            }
        except Exception:
            live = set()
        unit = (deploy.systemd_name or "").strip()
        service = (deploy.name or "").strip().lower()
        for key, item in list(self._items.items()):
            checker = (getattr(item, "checker", "") or "").strip()
            if not checker.endswith("_warning") or checker in live:
                continue
            item_unit = (getattr(item, "unit", "") or "").strip()
            if unit and item_unit and item_unit != unit:
                continue
            if not item_unit:
                item_service = (getattr(item, "service", "") or "").strip().lower()
                if item_service != service:
                    continue
            self._drop_item(key)

    def _drop_stale_logger_cards(self, deploy: Deploy, healthcheck_result: HealthcheckResult):
        """Remove logger cards that this check no longer reports, including the old combined card."""
        if self.healthcheck_settings.logger_idle_enabled():
            live = live_logger_checkers(
                (healthcheck_result.result or {}).get("results")
                if isinstance(getattr(healthcheck_result, "result", None), dict) else []
            )
        else:
            live = set()
        unit = (deploy.systemd_name or "").strip()
        self._drop_item(hash(f"deploy-healthcheck:{unit}-_logger_idle"))
        service = (deploy.name or "").strip().lower()
        category = (getattr(getattr(deploy, "machine", None), "category", "") or "").strip().lower()
        for key, item in list(self._items.items()):
            checker = (getattr(item, "checker", "") or "").strip().lower()
            if not is_logger_idle_checker(checker) or checker in live:
                continue
            item_unit = (getattr(item, "unit", "") or "").strip()
            if unit and item_unit and item_unit != unit:
                continue
            if not item_unit:
                item_service = (getattr(item, "service", "") or "").strip().lower()
                item_category = (getattr(item, "category", "") or "").strip().lower()
                if item_service != service or item_category != category:
                    continue
            self._drop_item(key)

    def _on_deploy_healthcheck_bad(self, deploy: Deploy, healthcheck_result: HealthcheckResult):
        self._publish_deploy_card(deploy, healthcheck_result)

    def _on_deploy_healthcheck_fixed(self, deploy: Deploy, healthcheck_result: HealthcheckResult):
        self._push(
            Item(category=deploy.machine.category, name=f"⚙️ {deploy.name}",
                 service=deploy.name or "",
                 env=_deploy_env(deploy),
                 machine_ip=deploy.machine.ip or "",
                 unit=deploy.systemd_name or "",
                 hasError=False,
                 message=f"{json.dumps(healthcheck_result)}\n\nMachine: {deploy.machine.ip} ({deploy.machine.name})",
                 id=f"deploy-healthcheck:{deploy.systemd_name}-hc"),
        )

    def _push_machine_info(self, machine: Machine, message, has_error):
        self._push(Item(category=machine.category, name=f"🖥  Machine {machine.ip} - [{machine.name}]",
                        machine_ip=machine.ip or "",
                        env=_clean_env(getattr(machine, "env", None)),
                        hasError=has_error, message=message, id=f"machine-healthcheck:{machine.ip}"))

    def _push_deploy_info(self, deploy: Deploy, message, has_error, checker="", has_warning=False):
        if is_logger_idle_checker(checker):
            self._push_logger_problems(deploy, message, checker)
            return
        name = f"⚙️ {deploy.name}-{deploy.machine.category} - [{_get_checker_desc(checker)}]"
        self._push(
            Item(category=deploy.machine.category,
                 name=name,
                 service=deploy.name or "",
                 env=_deploy_env(deploy),
                 machine_ip=deploy.machine.ip or "",
                 unit=deploy.systemd_name or "",
                 checker=checker or "",
                 hasError=has_error and not has_warning,
                 hasWarning=has_warning,
                 message=f"{message}\n\nMachine: {deploy.machine.ip} ({deploy.machine.name})",
                 id=f"deploy-healthcheck:{deploy.systemd_name}-{checker}"),
        )

    def _push_logger_problems(self, deploy: Deploy, message, checker: str):
        """One card per logger that stopped writing. Loggers still inside the limit are skipped."""
        if not self.healthcheck_settings.logger_idle_enabled():
            return
        problems = logger_idle_problems(message)
        source = (checker or "").strip()
        split = source.lower() in ("", "_logger_idle")
        for channel, row in problems:
            child = logger_idle_checker(channel) if split else source
            body = "warning:" + json.dumps({channel: row}, ensure_ascii=False)
            self._push(
                Item(category=deploy.machine.category,
                     name=logger_idle_card_name(deploy.name, deploy.machine.category, child, body),
                     service=deploy.name or "",
                     env=_deploy_env(deploy),
                     machine_ip=deploy.machine.ip or "",
                     unit=deploy.systemd_name or "",
                     checker=child,
                     hasError=False,
                     hasWarning=True,
                     message=f"{body}\n\nMachine: {deploy.machine.ip} ({deploy.machine.name})",
                     id=f"deploy-healthcheck:{deploy.systemd_name}-{child}"),
            )

    def _on_machine_healthcheck_bad(self, symptoms: set, machine: Machine):
        self._push_machine_info(machine,
                                message=f"Issues on {machine.ip}: {_get_symptoms_desc(symptoms)}.\n{_get_machine_msg(machine)}",
                                has_error=True)

    def _on_machine_healthcheck_updated(self, machine: Machine):
        self._push_machine_info(machine,
                                message=_get_machine_msg(machine),
                                has_error=False)

    def _on_deploy_healthcheck_warning(self, deploy: Deploy, healthcheck_result: HealthcheckResult):
        for w in healthcheck_result.get_warnings():
            checker: str = w['checker']
            if checker == "_important_moments":
                continue
            if is_logger_idle_checker(checker) and not self.healthcheck_settings.logger_idle_enabled():
                continue
            output = w['output']
            output = output[output.index("warning:") + 8:].strip()
            if output and output != 'ok':
                self._push_deploy_info(
                    deploy,
                    message=f"warning:{output}",
                    has_error=False,
                    checker=checker,
                    has_warning=True,
                )

    def _on_healthcheck_normal(self, deploy: Deploy, data: dict):
        checker: str = data['checker']
        if checker == "_important_moments":
            return
        output = data['output']
        if (output and output not in ('healthcheck is not supported', 'db responded successfully',
                                      'db is not configured', 'null', 'warning:ok') and
                checker not in ('_check_redis', '_heartbeat', '_lifetime', '_check_failed')):
            self._push_deploy_info(deploy, message=output, has_error=False, checker=checker)

    # Disabled: this handler called alert methods that live on the alerts use case.
    # def _on_deploy_error_received(self, sender, data, project: HealthcheckResult):
    #     ...

    def init(self, **kwargs):
        self._items: dict[int, Item] = {}
        self._status_lock = threading.Lock()
        self._last_status: dict[str, str] | None = None
        self._logger = self.logger_service.get_file_logger("health-history")
        self._checklist_watch_ok = None
        self._checklist_watch_error = None
        self.hc.get_health().add_check(self._check_checklist_watch)
        self._watch_checklist_problems()
        self._deploy_sql_errors = defaultdict(lambda: defaultdict(dict))
        self._deploy_http_errors = defaultdict(lambda: defaultdict(dict))
        self._deploy_other_errors = defaultdict(lambda: defaultdict(dict))
        # self._test()
        # add_event(self._on_deploy_error_received, EVENT_DEPLOY_ERRORS_RECEIVED)
        add_event(self._on_deploy_healthcheck_warning, EVENT_DEPLOY_HEALTHCHECK_WARNING_FIXED)
        add_event(self._on_deploy_healthcheck_warning, EVENT_DEPLOY_HEALTHCHECK_WARNING)
        add_event(self._on_machine_healthcheck_bad, EVENT_MACHINE_HEALTHCHECK_BAD)
        add_event(self._on_machine_healthcheck_updated, EVENT_MACHINE_HEALTHCHECK_UPDATED)
        add_event(self._on_machine_healthcheck_updated, EVENT_MACHINE_HEALTHCHECK_FIXED)
        add_event(self._on_deploy_healthcheck_bad, EVENT_DEPLOY_HEALTHCHECK_BAD)
        add_event(self._on_deploy_healthcheck_fixed, EVENT_DEPLOY_HEALTHCHECK_FIXED)
        add_event(self._on_deploy_healthcheck_completed, EVENT_DEPLOY_HEALTHCHECK_COMPLETED)
        add_event(self._on_healthcheck_normal, EVENT_DEPLOY_HEALTHCHECK_NORMAL)
        add_event(self._on_sentry_event, EVENT_SENTRY_EVENT)
        # add_event(self._on_deploy_action_finished, EVENT_DEPLOY_STOPPED)
        # add_event(self._on_deploy_action_finished, EVENT_DEPLOY_RESTARTED)
        # add_event(self._on_deploy_error_received, EVENT_DEPLOY_ERRORS_RECEIVED)
        # add_event(self._on_sentry_event_received, EVENT_SENTRY_EVENT)

