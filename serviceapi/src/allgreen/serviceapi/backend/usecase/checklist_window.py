"""Checklist statistics for a 24 hour UTC window. adminapi renders them into the daily report."""

import base64
import binascii
import datetime
import hmac
from dataclasses import dataclass
from typing import Iterable, Protocol

from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException, ERR_REASON_ACCESS_DENIED, ERR_REASON_VALIDATION

from src.allgreen.serviceapi.backend.repo.checklist_history import ChecklistHistoryRepo
from src.allgreen.serviceapi.backend.utc import as_utc_naive, iso_z, utc_now

WINDOW = datetime.timedelta(hours=24)
TONES = ("success", "overdue", "error", "waiting")
PROBLEM_TONES = ("error", "overdue")


class ChecklistWindowUseCase(Protocol):

    def window(self, started_at: str | None, authorization: str | None = None) -> dict:
        ...


def parse_started_at(value) -> datetime.datetime:
    """Naive UTC instant T. Empty means now."""
    if value is None or str(value).strip() == "":
        return utc_now().replace(microsecond=0)
    parsed = as_utc_naive(str(value).strip())
    if parsed is None:
        raise CoreException(message="started_at must be an ISO instant, e.g. 2026-12-22T06:00:00Z",
                            reason=ERR_REASON_VALIDATION)
    return parsed


def window_bounds(started_at: datetime.datetime) -> tuple[datetime.datetime, datetime.datetime]:
    """[T-24h, T)."""
    return started_at - WINDOW, started_at


def days_to_load(start: datetime.datetime, end: datetime.datetime) -> list[datetime.date]:
    """Snapshot days are stand-local dates, so take one extra UTC date on each side."""
    first = start.date() - datetime.timedelta(days=1)
    last = end.date() + datetime.timedelta(days=1)
    days = []
    day = first
    while day <= last:
        days.append(day)
        day += datetime.timedelta(days=1)
    return days


def tone_of(status) -> str:
    """Same mapping as storedTone in the web UI."""
    text = str(status or "")
    if text in ("error", "success", "overdue"):
        return text
    return "waiting"


def step_moment(step: dict) -> tuple[datetime.datetime | None, str]:
    """The instant that places a step in a window: expected_at, else actual_at."""
    expected = as_utc_naive(step.get("expected_at"))
    if expected is not None:
        return expected, "expected"
    actual = as_utc_naive(step.get("actual_at"))
    if actual is not None:
        return actual, "actual"
    return None, ""


def in_window(moment: datetime.datetime | None, start: datetime.datetime, end: datetime.datetime) -> bool:
    return moment is not None and start <= moment < end


def _empty_counts() -> dict:
    return {tone: 0 for tone in TONES}


def _local_clock(moment: datetime.datetime, zone: str) -> str:
    text = (zone or "").strip()
    if not text:
        return ""
    try:
        from zoneinfo import ZoneInfo
        aware = moment.replace(tzinfo=datetime.timezone.utc).astimezone(ZoneInfo(text))
    except Exception:
        return ""
    return aware.strftime("%Y-%m-%d %H:%M")


def collect(day_groups: Iterable[list[dict]], start: datetime.datetime, end: datetime.datetime) -> dict:
    """Keep steps whose moment falls in [start, end), drop repeats across days, count by tone."""
    seen = set()
    totals = _empty_counts()
    services: dict[str, dict] = {}
    problems = []
    for groups in day_groups:
        for group in groups or []:
            service_name = str(group.get("service_name") or group.get("service") or "")
            service = str(group.get("service") or service_name)
            zone = str(group.get("timezone") or "")
            for card in group.get("checklists") or []:
                checklist_id = str(card.get("id") or "")
                for step in card.get("steps") or []:
                    if not isinstance(step, dict):
                        continue
                    moment, _kind = step_moment(step)
                    if not in_window(moment, start, end):
                        continue
                    name = str(step.get("name") or "")
                    key = (service_name, checklist_id, name, iso_z(moment))
                    if key in seen:
                        continue
                    seen.add(key)
                    tone = tone_of(step.get("status"))
                    totals[tone] += 1
                    bucket = services.setdefault(service_name, {
                        "service": service,
                        "service_name": service_name,
                        "timezone": zone,
                        "counts": _empty_counts(),
                    })
                    if zone and not bucket["timezone"]:
                        bucket["timezone"] = zone
                    bucket["counts"][tone] += 1
                    if tone in PROBLEM_TONES:
                        problems.append(_problem(step, tone, service, service_name, card, zone))
    for bucket in services.values():
        bucket["total"] = sum(bucket["counts"].values())
    problems.sort(key=lambda row: (row["time"] or "", row["service"].lower(), row["step"]))
    return {
        "window_start": iso_z(start),
        "window_end": iso_z(end),
        "totals": {**totals, "total": sum(totals.values())},
        "services": sorted(services.values(), key=lambda item: item["service"].lower()),
        "problems": problems,
    }


def _problem(step: dict, tone: str, service: str, service_name: str, card: dict, zone: str) -> dict:
    actual = as_utc_naive(step.get("actual_at"))
    expected = as_utc_naive(step.get("expected_at"))
    moment = actual or expected
    return {
        "tone": tone,
        "service": service,
        "service_name": service_name,
        "checklist": str(card.get("title") or card.get("id") or ""),
        "step": str(step.get("action") or "").strip() or str(step.get("name") or ""),
        "time": iso_z(moment),
        "time_kind": "actual" if actual is not None else "expected",
        "local_time": _local_clock(moment, zone) if moment is not None else "",
        "timezone": zone,
        "result": str(step.get("result") or ""),
    }


def basic_credentials(header: str | None) -> tuple[str, str] | None:
    text = (header or "").strip()
    if not text.lower().startswith("basic "):
        return None
    try:
        decoded = base64.b64decode(text[6:].strip()).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError):
        return None
    if ":" not in decoded:
        return None
    username, password = decoded.split(":", 1)
    return username, password


@dataclass
class _Auth:
    username: str = ""
    password: str = ""


@bean(auth=("auth", _Auth, _Auth()))
class ChecklistWindowUseCaseImpl(ChecklistWindowUseCase):
    checklist_history: ChecklistHistoryRepo

    def window(self, started_at: str | None, authorization: str | None = None) -> dict:
        self._check_s2s(authorization)
        start, end = window_bounds(parse_started_at(started_at))
        return collect((self.checklist_history.for_day(day) for day in days_to_load(start, end)), start, end)

    def _check_s2s(self, authorization: str | None):
        """Same Basic pair adminapi keeps under serviceapi.s2s. No password configured means no check."""
        if not self.auth.password:
            return
        offered = basic_credentials(authorization)
        if offered is None:
            raise CoreException(message="Access denied", reason=ERR_REASON_ACCESS_DENIED)
        username, password = offered
        if not (hmac.compare_digest(username.encode(), (self.auth.username or "").encode())
                and hmac.compare_digest(password.encode(), self.auth.password.encode())):
            raise CoreException(message="Access denied", reason=ERR_REASON_ACCESS_DENIED)
