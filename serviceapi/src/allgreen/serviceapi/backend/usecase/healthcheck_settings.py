import json
import threading
from dataclasses import dataclass

from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException

from src.allgreen.serviceapi.backend.repo.db import DB
from src.allgreen.serviceapi.backend.repo.healthcheck import HealthcheckRepo
from src.allgreen.serviceapi.backend.repo.schema import RuntimeSettingM
from src.allgreen.serviceapi.backend.usecase.logger_cards import is_logger_idle_checker

_KEY = "healthcheck"

# Defaults used until Settings applies a value, and when a service has no override.
_DEFAULTS = {
    "ignore_dev_deploys": True,
    "ignore_dev_machines": True,
    "server_response_max_time_sec": 6.0,
    "external_urls_response_max_time_sec": 10.0,
    "port_max_latency_seconds": 10.0,
    "checklist_late_tolerance_min": 10.0,
    "check_interval_sec": 300,
    "page_refresh_sec": 10,
    "cpu_used_percent": 98.0,
    "disk_used_percent": 80.0,
    "ram_used_percent": 90.0,
    "logger_idle_checks": True,
}

# Limits a single service may replace. Machine load and schedules stay global.
_SERVICE_LIMITS = {
    "server_response_max_time_sec": ("Service response limit", 0.1, 600),
    "external_urls_response_max_time_sec": ("Outbound call limit", 0.1, 600),
    "port_max_latency_seconds": ("Port response limit", 0.1, 600),
    "checklist_late_tolerance_min": ("Checklist lateness tolerance", 0, 1440),
}


@dataclass
class _Config:
    ignore_dev_deploys: bool = True
    ignore_dev_machines: bool = True


def _bool(value, fallback: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    if value is None:
        return fallback
    return bool(value)


def _number(value, fallback: float, low: float, high: float, label: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise CoreException(message=f"{label} must be a number")
    if number < low or number > high:
        raise CoreException(message=f"{label} must be between {low:g} and {high:g}")
    return number


def public_view(values: dict) -> dict:
    return {
        "check_interval_min": int(values["check_interval_sec"]) // 60,
        "page_refresh_sec": int(values["page_refresh_sec"]),
        "ignore_dev_deploys": bool(values["ignore_dev_deploys"]),
        "ignore_dev_machines": bool(values["ignore_dev_machines"]),
        "server_response_max_time_sec": values["server_response_max_time_sec"],
        "external_urls_response_max_time_sec": values["external_urls_response_max_time_sec"],
        "port_max_latency_seconds": values["port_max_latency_seconds"],
        "checklist_late_tolerance_min": values["checklist_late_tolerance_min"],
        "cpu_used_percent": values["cpu_used_percent"],
        "disk_used_percent": values["disk_used_percent"],
        "ram_used_percent": values["ram_used_percent"],
        "logger_idle_checks": bool(values["logger_idle_checks"]),
    }


def normalize(body: dict, fallback: dict) -> dict:
    body = body or {}
    minutes = _number(body.get("check_interval_min", fallback["check_interval_sec"] / 60),
                      fallback["check_interval_sec"] / 60, 1, 1440, "Service check interval")
    return {
        "check_interval_sec": int(minutes) * 60,
        "page_refresh_sec": int(_number(body.get("page_refresh_sec", fallback["page_refresh_sec"]),
                                        fallback["page_refresh_sec"], 5, 3600, "Service page refresh")),
        "ignore_dev_deploys": _bool(body.get("ignore_dev_deploys"), fallback["ignore_dev_deploys"]),
        "ignore_dev_machines": _bool(body.get("ignore_dev_machines"), fallback["ignore_dev_machines"]),
        "server_response_max_time_sec": _number(
            body.get("server_response_max_time_sec", fallback["server_response_max_time_sec"]),
            fallback["server_response_max_time_sec"], 0.1, 600, "Service response limit"),
        "external_urls_response_max_time_sec": _number(
            body.get("external_urls_response_max_time_sec", fallback["external_urls_response_max_time_sec"]),
            fallback["external_urls_response_max_time_sec"], 0.1, 600, "Outbound call limit"),
        "port_max_latency_seconds": _number(
            body.get("port_max_latency_seconds", fallback["port_max_latency_seconds"]),
            fallback["port_max_latency_seconds"], 0.1, 600, "Port response limit"),
        "checklist_late_tolerance_min": _number(
            body.get("checklist_late_tolerance_min", fallback["checklist_late_tolerance_min"]),
            fallback["checklist_late_tolerance_min"], 0, 1440, "Checklist lateness tolerance"),
        "cpu_used_percent": _number(body.get("cpu_used_percent", fallback["cpu_used_percent"]),
                                    fallback["cpu_used_percent"], 1, 100, "CPU limit"),
        "disk_used_percent": _number(body.get("disk_used_percent", fallback["disk_used_percent"]),
                                     fallback["disk_used_percent"], 1, 100, "Disk limit"),
        "ram_used_percent": _number(body.get("ram_used_percent", fallback["ram_used_percent"]),
                                    fallback["ram_used_percent"], 1, 100, "Memory limit"),
        "logger_idle_checks": _bool(body.get("logger_idle_checks"), fallback["logger_idle_checks"]),
    }


def _service_name(name: str) -> str:
    cleaned = (name or "").strip().lower()
    if not cleaned or any(char in cleaned for char in "/\\\x00") or cleaned in {".", ".."}:
        raise CoreException(message="Unknown service")
    return cleaned


def _piece(value, limit: int) -> str:
    text = str(value or "").strip()
    if not text or len(text) > limit or any(char in text for char in "\r\n\x00"):
        return ""
    return text


def _same_checker(left, right) -> bool:
    return _piece(left, 200).casefold() == _piece(right, 200).casefold() and bool(_piece(left, 200))


def row_mutes(row: dict, unit: str, service: str, category: str, checker: str) -> bool:
    """A stored mute silences this check on one deploy, or on a service in one region when no deploy was stored."""
    if not isinstance(row, dict) or not _same_checker(row.get("checker"), checker):
        return False
    row_unit = _piece(row.get("unit"), 300)
    unit = _piece(unit, 300)
    if row_unit:
        return bool(unit) and row_unit == unit
    return (_piece(row.get("service"), 200).lower() == _piece(service, 200).lower()
            and _piece(row.get("category"), 80).lower() == _piece(category, 80).lower()
            and bool(_piece(category, 80)))


def row_covers(row: dict, service: str, unit: str, category: str, checker: str) -> bool:
    """Rows the switch clears when tracking for this card is turned back on."""
    if not isinstance(row, dict):
        return False
    if _piece(row.get("service"), 200).lower() != service:
        return False
    if not _same_checker(row.get("checker"), checker):
        return False
    row_unit = _piece(row.get("unit"), 300)
    unit = _piece(unit, 300)
    if unit and row_unit:
        return row_unit == unit
    row_category = _piece(row.get("category"), 80).lower()
    category = _piece(category, 80).lower()
    return bool(category) and row_category == category


def remember_mute(rows: list, service: str, unit: str, category: str, checker: str, tracked: bool) -> list:
    kept = [row for row in rows if not row_covers(row, service, unit, category, checker)]
    if tracked:
        return kept
    kept.append({
        "service": service,
        "unit": _piece(unit, 300),
        "category": _piece(category, 80).lower(),
        "checker": _piece(checker, 200),
    })
    return kept


def clean_muted(raw) -> list:
    if not isinstance(raw, list):
        return []
    rows = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        service = _piece(item.get("service"), 200).lower()
        checker = _piece(item.get("checker"), 200)
        unit = _piece(item.get("unit"), 300)
        category = _piece(item.get("category"), 80).lower()
        if not service or not checker or not (unit or category):
            continue
        rows.append({"service": service, "unit": unit, "category": category, "checker": checker})
    return rows


@bean(config=("healthcheck", _Config, _Config()))
class HealthcheckSettings:
    """Live health defaults, plus a limit override for one service."""

    db: DB

    def init(self, **kwargs):
        self.wake = threading.Event()
        self.wake_machines = threading.Event()
        self._lock = threading.Lock()
        self.values = dict(_DEFAULTS)
        self.values["ignore_dev_deploys"] = bool(self.config.ignore_dev_deploys)
        self.values["ignore_dev_machines"] = bool(self.config.ignore_dev_machines)
        self.services: dict[str, dict] = {}
        self.muted: list[dict] = []
        self._load()

    def snapshot(self) -> dict:
        with self._lock:
            return dict(self.values)

    def limit(self, service: str, key: str) -> float:
        name = (service or "").strip().lower()
        with self._lock:
            override = (self.services.get(name) or {}).get(key)
            if override is not None:
                return float(override)
            return float(self.values[key])

    def limit_for(self, names: list[str], key: str) -> float:
        """Override for the first known service name, otherwise the global default."""
        with self._lock:
            for raw in names:
                name = (raw or "").strip().lower()
                if not name:
                    continue
                override = (self.services.get(name) or {}).get(key)
                if override is not None:
                    return float(override)
                if "__name_" in name:
                    try:
                        short = name.split("__name_")[1].split("__")[0]
                    except IndexError:
                        short = ""
                    override = (self.services.get(short) or {}).get(key)
                    if override is not None:
                        return float(override)
            return float(self.values[key])

    def view(self, _arg=None) -> dict:
        return public_view(self.snapshot())

    def apply(self, body: dict) -> dict:
        current = self.snapshot()
        applied = normalize(body, current)
        with self._lock:
            self.values = applied
            self._save()
        self.wake.set()
        self.wake_machines.set()
        return public_view(applied)

    def view_service(self, name: str) -> dict:
        service = _service_name(name)
        base = self.snapshot()
        with self._lock:
            override = dict(self.services.get(service) or {})
        limits = {}
        for key in _SERVICE_LIMITS:
            limits[key] = float(override[key]) if key in override else float(base[key])
        return {
            "service": service,
            "limits": limits,
            "overrides": sorted(key for key in override.keys() if key in _SERVICE_LIMITS),
            "defaults": {key: base[key] for key in _SERVICE_LIMITS},
            "muted_checks": self.muted_for(service),
        }

    def muted_for(self, service: str) -> list:
        name = (service or "").strip().lower()
        with self._lock:
            return [dict(row) for row in self.muted if row.get("service") == name]

    def muted_view(self) -> list:
        with self._lock:
            return [dict(row) for row in self.muted]

    def logger_idle_enabled(self) -> bool:
        return bool(self.snapshot().get("logger_idle_checks", True))

    def checker_muted(self, unit: str, service: str, category: str, checker: str) -> bool:
        if is_logger_idle_checker(checker) and not self.logger_idle_enabled():
            return True
        with self._lock:
            rows = list(self.muted)
        return any(row_mutes(row, unit, service, category, checker) for row in rows)

    def set_tracked(self, name: str, unit: str, category: str, checker: str, tracked: bool) -> dict:
        service = _service_name(name)
        checker_text = _piece(checker, 200)
        unit_text = _piece(unit, 300)
        category_text = _piece(category, 80).lower()
        if not checker_text or not (unit_text or category_text):
            raise CoreException(message="Unknown check")
        with self._lock:
            self.muted = remember_mute(self.muted, service, unit_text, category_text, checker_text, bool(tracked))
            self._save()
        return self.view_service(service)

    def apply_service(self, name: str, body: dict) -> dict:
        service = _service_name(name)
        body = dict(body or {})
        track = body.pop("track_check", None)
        if isinstance(track, dict):
            self.set_tracked(
                service,
                track.get("unit"),
                track.get("category"),
                track.get("checker"),
                _bool(track.get("tracked"), True),
            )
            if not body:
                return self.view_service(service)
        base = self.snapshot()
        with self._lock:
            current = dict(self.services.get(service) or {})
            if body.get("reset"):
                self.services.pop(service, None)
            else:
                for key, (label, low, high) in _SERVICE_LIMITS.items():
                    if key not in body:
                        continue
                    current[key] = _number(body.get(key), base[key], low, high, label)
                if current:
                    self.services[service] = current
                else:
                    self.services.pop(service, None)
            self._save()
        self.wake.set()
        return self.view_service(service)

    def _load(self):
        row = RuntimeSettingM.get_or_none(RuntimeSettingM.key == _KEY)
        if row is None or not row.value:
            return
        try:
            stored = json.loads(row.value)
        except json.JSONDecodeError:
            return
        if not isinstance(stored, dict):
            return
        merged = dict(self.values)
        for key in _DEFAULTS:
            if key in stored:
                merged[key] = stored[key]
        services = stored.get("services") if isinstance(stored.get("services"), dict) else {}
        clean = {}
        for name, limits in services.items():
            if not isinstance(name, str) or not isinstance(limits, dict):
                continue
            kept = {key: limits[key] for key in _SERVICE_LIMITS if key in limits}
            if kept:
                clean[name.strip().lower()] = kept
        with self._lock:
            self.values = merged
            self.services = clean
            self.muted = clean_muted(stored.get("muted_checks"))

    def _save(self):
        payload = json.dumps({**self.values, "services": self.services, "muted_checks": self.muted})
        row = RuntimeSettingM.get_or_none(RuntimeSettingM.key == _KEY)
        if row is None:
            RuntimeSettingM.create(key=_KEY, value=payload)
            return
        row.value = payload
        row.save()


def _unit_name(name: str) -> str:
    cleaned = (name or "").strip()
    if not cleaned or len(cleaned) > 300 or any(char in cleaned for char in "/\\\x00"):
        raise CoreException(message="Unknown service")
    return cleaned


@bean
class ServiceHealthcheckSwitch:
    """Turns the periodic healthcheck of one service on or off."""

    healthcheck_repo: HealthcheckRepo
    settings: HealthcheckSettings

    def set_enabled(self, service: str, enabled: bool) -> dict:
        unit = _unit_name(service)
        disabled = self.healthcheck_repo.set_disabled(unit, not bool(enabled))
        self.settings.wake.set()
        return {"service": unit, "healthcheck_enabled": not disabled}
