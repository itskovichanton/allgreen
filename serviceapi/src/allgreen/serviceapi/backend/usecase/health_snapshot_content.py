"""Formatting shared by the PDF and HTML health snapshots. Works on the service_history JSON only."""

from __future__ import annotations

import datetime
import re
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from src.allgreen.serviceapi.backend.utc import as_utc_naive

TITLE = "Allgreen health snapshot"

# Paper-and-sage palette of the adminapi daily report PDF.
GREEN = "#5d7364"
GREEN_DARK = "#3f5246"
GREEN_SOFT = "#8a9a90"
GREEN_PALE = "#eef1ee"
GREEN_WASH = "#f6f7f5"
GREEN_LINE = "#d5dbd6"
INK = "#2c312e"
MUTED = "#6d746f"
WHITE = "#ffffff"

STATUSES = ("ok", "warning", "error", "unknown")
STATUS_LABELS = {
    "ok": "Ok",
    "warning": "Warning",
    "error": "Error",
    "unknown": "No data",
}
SUMMARY = (
    ("ok", "Without problems", "ok_seconds"),
    ("warning", "Warning", "warning_seconds"),
    ("error", "Error", "error_seconds"),
    ("unknown", "No data", "unknown_seconds"),
)
# Same tones as the Health History bar on the board.
STATUS_COLORS = {
    "ok": "#3cae3a",
    "warning": "#f5a524",
    "error": "#d92d20",
    "unknown": "#c7c7cc",
}
STATUS_TEXT_COLORS = {
    "ok": "#3f7f3d",
    "warning": "#c4840a",
    "error": "#d92d20",
    "unknown": "#6d746f",
}
FUTURE_COLOR = "#f2f2f4"
MACHINES_TITLE = "Machines"

ACTION_LABELS = {
    "restart": "Restart",
    "stop": "Stop",
    "start": "Start",
}
ACTION_STATUS_LABELS = {
    "running": "Running",
    "done": "Done",
    "failed": "Failed",
}
ACTION_STATUS_COLORS = {
    "running": GREEN,
    "done": STATUS_COLORS["ok"],
    "failed": STATUS_COLORS["error"],
}
NO_EVENTS = "No events on this day."
ACTION_MARK_COLOR = "#2f5d8c"


@dataclass
class BarPart:
    status: str
    left: float
    width: float


@dataclass
class ProblemRow:
    name: str
    status: str
    label: str
    range: str
    duration: str
    message: str
    start_ms: float = 0
    end_ms: float = 0


@dataclass
class ActionRow:
    action: str
    label: str
    name: str
    status: str
    status_label: str
    range: str
    duration: str
    fields: list[tuple[str, str]]
    start_ms: float = 0
    end_ms: float = 0


@dataclass
class ActionMark:
    left: float
    width: float
    title: str


def fmt_duration(total_seconds) -> str:
    seconds = max(0, round(float(total_seconds or 0)))
    if seconds == 0:
        return "0m"
    if seconds < 60:
        return f"{seconds}s"
    minutes = round(seconds / 60)
    hours, rest = divmod(minutes, 60)
    return f"{hours}h {rest}m" if hours else f"{rest}m"


def snapshot_title(journal: dict) -> str:
    if journal.get("kind") == "machines":
        return MACHINES_TITLE
    return str(journal.get("service") or "").strip() or "Service"


def snapshot_subtitle(journal: dict) -> str:
    parts = [snapshot_title(journal)]
    category = str(journal.get("category") or "").strip()
    if category and journal.get("kind") != "machines":
        parts.append(category)
    parts.append(f"{journal.get('day') or ''} ({journal.get('tz') or 'UTC'})")
    return " · ".join(parts)


def snapshot_filename(journal: dict, extension: str) -> str:
    """ASCII name for Content-Disposition, e.g. allgreen-health-inn-ru-2026-12-23.pdf."""
    if journal.get("kind") == "machines":
        slug = "machines"
    else:
        slug = re.sub(r"[^a-z0-9]+", "-", snapshot_title(journal).lower()).strip("-") or "service"
    day = re.sub(r"[^0-9-]", "", str(journal.get("day") or "")) or "day"
    return f"allgreen-health-{slug[:60]}-{day}.{extension}"


def _zone(journal: dict) -> ZoneInfo:
    try:
        return ZoneInfo(str(journal.get("tz") or "UTC"))
    except Exception:
        return ZoneInfo("UTC")


def _local(value, zone: ZoneInfo) -> datetime.datetime | None:
    moment = as_utc_naive(value)
    if moment is None:
        return None
    return moment.replace(tzinfo=datetime.timezone.utc).astimezone(zone)


def clock_on_day(value, journal: dict) -> str:
    """HH:MM in the snapshot timezone, with DD.MM when the instant falls outside the selected day."""
    local = _local(value, _zone(journal))
    if local is None:
        return "—"
    clock = local.strftime("%H:%M")
    return clock if local.date().isoformat() == journal.get("day") else f"{local.strftime('%d.%m')} {clock}"


def _window(journal: dict) -> tuple[datetime.datetime | None, float]:
    start = as_utc_naive(journal.get("window_start"))
    end = as_utc_naive(journal.get("window_end"))
    if start is None or end is None or end <= start:
        return None, 0.0
    return start, (end - start).total_seconds()


def _percent_at(value, start: datetime.datetime, span: float) -> float:
    moment = as_utc_naive(value)
    if moment is None or not span:
        return 0.0
    return min(100.0, max(0.0, (moment - start).total_seconds() / span * 100))


def bar_parts(journal: dict) -> list[BarPart]:
    start, span = _window(journal)
    if start is None:
        return []
    parts = []
    for segment in journal.get("segments") or []:
        left = _percent_at(segment.get("start"), start, span)
        width = _percent_at(segment.get("end"), start, span) - left
        if width <= 0:
            continue
        status = segment.get("status") if segment.get("status") in STATUS_LABELS else "unknown"
        parts.append(BarPart(status=status, left=left, width=width))
    return parts


def future_left(journal: dict) -> float:
    """Where the not-yet-observed rest of today starts, in percent. 100 means nothing is in the future."""
    start, span = _window(journal)
    observed = as_utc_naive(journal.get("observed_end"))
    end = as_utc_naive(journal.get("window_end"))
    if start is None or observed is None or end is None or observed >= end:
        return 100.0
    return _percent_at(journal.get("observed_end"), start, span)


def axis_ticks(journal: dict) -> list[tuple[str, float]]:
    """00/06/12/18/24 local, placed by real instants so DST days stay honest."""
    labels = ["00:00", "06:00", "12:00", "18:00", "24:00"]
    start, span = _window(journal)
    ticks = [(label, index * 25.0) for index, label in enumerate(labels)]
    try:
        day = datetime.date.fromisoformat(str(journal.get("day") or ""))
    except ValueError:
        return ticks
    if start is None:
        return ticks
    zone = _zone(journal)
    for index in (1, 2, 3):
        local = datetime.datetime.combine(day, datetime.time(index * 6), tzinfo=zone)
        ticks[index] = (labels[index], _percent_at(local, start, span))
    return ticks


_LEADING_EMOJI = re.compile(r"^(?:🖥|⚙)\uFE0F?\s*")


def card_name(value) -> str:
    """Drop the leading gear/monitor emoji the board stores on card titles."""
    return _LEADING_EMOJI.sub("", str(value or "")).strip()


def problem_rows(journal: dict) -> list[ProblemRow]:
    rows = []
    for problem in journal.get("problems") or []:
        status = problem.get("status") if problem.get("status") in STATUS_LABELS else "unknown"
        start = as_utc_naive(problem.get("start"))
        end = as_utc_naive(problem.get("end"))
        seconds = (end - start).total_seconds() if start and end else 0
        rows.append(ProblemRow(
            name=card_name(problem.get("name") or problem.get("card_key") or ""),
            status=status,
            label=STATUS_LABELS[status],
            range=f"{clock_on_day(problem.get('start'), journal)}–{clock_on_day(problem.get('end'), journal)}",
            duration=fmt_duration(seconds),
            message=str(problem.get("message") or ""),
            start_ms=start.timestamp() if start else 0,
            end_ms=end.timestamp() if end else 0,
        ))
    return rows


def _still_today(journal: dict) -> bool:
    observed = as_utc_naive(journal.get("observed_end"))
    end = as_utc_naive(journal.get("window_end"))
    return observed is not None and end is not None and observed < end


def action_rows(journal: dict) -> list[ActionRow]:
    rows = []
    today = _still_today(journal)
    for item in journal.get("actions") or []:
        action = str(item.get("action") or "").strip().lower()
        status = str(item.get("status") or "").strip().lower()
        start = as_utc_naive(item.get("start"))
        end = as_utc_naive(item.get("end"))
        seconds = (end - start).total_seconds() if start and end else 0
        running = status == "running"
        end_text = "now" if running and today else clock_on_day(item.get("end"), journal)
        status_label = ACTION_STATUS_LABELS.get(status, status.capitalize() or "Unknown")
        fields = [
            ("By", str(item.get("actor") or "").strip() or "unknown"),
            ("Reason", str(item.get("reason") or "").strip() or "—"),
            ("Machine", str(item.get("machine_ip") or "").strip()),
            ("Unit", str(item.get("systemd_name") or "").strip()),
            ("Env", str(item.get("env") or "").strip()),
            ("Status", status_label),
            ("Error", str(item.get("error") or "").strip()),
            ("Details", str(item.get("details") or "").strip()),
        ]
        rows.append(ActionRow(
            action=action,
            label=ACTION_LABELS.get(action, action.capitalize() or "Action"),
            name=card_name(item.get("name") or item.get("systemd_name") or ""),
            status=status if status in ACTION_STATUS_COLORS else "done",
            status_label=status_label,
            range=f"{clock_on_day(item.get('start'), journal)}–{end_text}",
            duration=fmt_duration(seconds),
            fields=[(label, value) for label, value in fields if value],
            start_ms=start.timestamp() if start else 0,
            end_ms=end.timestamp() if end else 0,
        ))
    return rows


def journal_cards(journal: dict) -> list[tuple[str, ProblemRow | ActionRow]]:
    """Problems and actions in one list, newest end first so a card that lasts until now is on top."""
    cards: list[tuple[str, ProblemRow | ActionRow]] = [
        *(("problem", row) for row in problem_rows(journal)),
        *(("action", row) for row in action_rows(journal)),
    ]
    cards.sort(key=lambda item: (item[1].end_ms, item[1].start_ms), reverse=True)
    return cards


def action_marks(journal: dict) -> list[ActionMark]:
    """Restart / stop / start spans on the same day bar as the health segments."""
    start, span = _window(journal)
    if start is None:
        return []
    marks = []
    for item in journal.get("actions") or []:
        left = _percent_at(item.get("start"), start, span)
        width = _percent_at(item.get("end"), start, span) - left
        if width <= 0:
            width = 0.35
        action = str(item.get("action") or "").strip().lower()
        label = ACTION_LABELS.get(action, action.capitalize() or "Action")
        name = card_name(item.get("name") or item.get("systemd_name") or "")
        marks.append(ActionMark(
            left=left,
            width=min(width, max(0.0, 100.0 - left)),
            title=f"{label} {name}".strip(),
        ))
    return marks
