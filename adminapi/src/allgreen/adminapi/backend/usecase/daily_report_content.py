"""Formatting for the daily report: dates, mail subject and bodies, schedule slots. No I/O here."""

import datetime
import json
import re
from html import escape

from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException

GREEN = "#1f8a38"
GREEN_DARK = "#14662a"
GREEN_BRIGHT = "#3dce55"
GREEN_PALE = "#e7f7e4"
GREEN_WASH = "#f4fbf3"
INK = "#1a1a1c"
MUTED = "#5f6b62"

TONES = ("success", "overdue", "error", "waiting")
TONE_LABELS = {"success": "Success", "overdue": "Overdue", "error": "Error", "waiting": "Waiting"}
TONE_COLORS = {"success": "#22a046", "overdue": "#d48806", "error": "#d93838", "waiting": "#8a9099"}
TONE_BACKGROUNDS = {"success": "#e3f6e6", "overdue": "#fdf1d6", "error": "#fbe2e2", "waiting": "#eceef1"}

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_CLOCK = re.compile(r"^(\d{1,2}):(\d{2})(?::\d{2})?$")

FORMATS = ("pdf", "html")
FORMAT_LABELS = {"pdf": "PDF", "html": "HTML"}
FORMAT_MIME = {"pdf": "application/pdf", "html": "text/html"}
DEFAULT_FORMATS = ("pdf",)
SECTIONS = ("checklists", "checklist_problems", "by_service", "health")
SECTION_LABELS = {
    "checklists": "Checklists",
    "checklist_problems": "Checklist problems",
    "by_service": "By service",
    "health": "Health and actions",
}


def _choices(raw, allowed: tuple, name: str) -> list[str]:
    if not isinstance(raw, list):
        raise CoreException(message=f"{name} must be a list of: {', '.join(allowed)}")
    picked = {str(item).strip().lower() for item in raw}
    unknown = sorted(picked - set(allowed))
    if unknown:
        raise CoreException(message=f"Unknown {name}: {', '.join(unknown)}")
    return [item for item in allowed if item in picked]


def parse_formats(raw) -> list[str]:
    """Save body → canonical list. At least one format."""
    formats = _choices(raw, FORMATS, "formats")
    if not formats:
        raise CoreException(message="Choose at least one report format")
    return formats


def parse_sections(raw) -> list[str]:
    """Save body → canonical list. At least one section."""
    sections = _choices(raw, SECTIONS, "sections")
    if not sections:
        raise CoreException(message="Choose at least one report section")
    return sections


def _stored(text, allowed: tuple, default: tuple) -> list[str]:
    try:
        loaded = json.loads(text or "[]")
    except (TypeError, json.JSONDecodeError):
        loaded = []
    picked = {str(item).strip().lower() for item in loaded} if isinstance(loaded, list) else set()
    chosen = [item for item in allowed if item in picked]
    return chosen or list(default)


def stored_formats(text) -> list[str]:
    """system_setting value → formats. Missing, empty or broken means PDF only."""
    return _stored(text, FORMATS, DEFAULT_FORMATS)


def stored_sections(text) -> list[str]:
    """system_setting value → sections. Missing, empty or broken means all of them."""
    return _stored(text, SECTIONS, SECTIONS)


def section_set(sections) -> set[str]:
    return set(SECTIONS) if sections is None else {item for item in sections if item in SECTIONS}


def section_heading(section: str, sections) -> str:
    """Problems and By service sit under the Checklists heading; without it they name the checklists themselves."""
    under_checklists = "checklists" in section_set(sections)
    if section == "checklist_problems":
        return "Problems" if under_checklists else "Checklist problems"
    if section == "by_service":
        return "By service" if under_checklists else "Checklists by service"
    return SECTION_LABELS[section]


def format_labels(formats) -> list[str]:
    return [FORMAT_LABELS[item] for item in FORMATS if item in (formats or DEFAULT_FORMATS)]


def attachment_line(formats) -> str:
    labels = format_labels(formats)
    if len(labels) > 1:
        return f"The full report is attached as {' and '.join(labels)} files."
    return f"The full report is attached as {'an' if labels == ['HTML'] else 'a'} {labels[0]} file."


def parse_iso(value) -> datetime.datetime | None:
    """Naive UTC from an ISO string with or without Z."""
    if isinstance(value, datetime.datetime):
        if value.tzinfo is not None:
            return value.astimezone(datetime.timezone.utc).replace(tzinfo=None)
        return value
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    return parsed


def iso_z(value: datetime.datetime) -> str:
    return value.replace(microsecond=0).isoformat() + "Z"


def fmt_day(value: datetime.datetime | datetime.date) -> str:
    """22 Dec 2026. Month names do not depend on the process locale."""
    return f"{value.day} {_MONTHS[value.month - 1]} {value.year}"


def fmt_stamp(value: datetime.datetime) -> str:
    return f"{fmt_day(value)} {value.strftime('%H:%M')}"


def fmt_short(value: datetime.datetime) -> str:
    return f"{value.day} {_MONTHS[value.month - 1]} {value.strftime('%H:%M')}"


def window_label(report: dict) -> str:
    start = parse_iso(report.get("window_start"))
    end = parse_iso(report.get("window_end"))
    if start is None or end is None:
        return ""
    return f"{fmt_stamp(start)} — {fmt_stamp(end)} UTC"


def email_subject(window_end: datetime.datetime) -> str:
    """Allgreen daily report — 22 Dec 2026, by the UTC date of the window end."""
    return f"Allgreen daily report — {fmt_day(window_end)}"


def totals(report: dict) -> dict:
    raw = report.get("totals") or {}
    return {tone: int(raw.get(tone) or 0) for tone in TONES}


def problem_count(report: dict) -> int:
    return len(report.get("problems") or [])


def health_rows(report: dict) -> list[dict]:
    """serviceapi /internal/health-window rows. Missing means an empty section."""
    rows = report.get("health")
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def health_counts(report: dict) -> dict:
    rows = health_rows(report)
    actions = [action for row in rows for action in row.get("actions") or []]
    return {
        "rows": len(rows),
        "services": sum(1 for row in rows if row.get("kind") != "machines"),
        "machines": any(row.get("kind") == "machines" for row in rows),
        "problems": sum(len(row.get("problems") or []) for row in rows),
        "actions": len(actions),
        "failed_actions": sum(1 for action in actions if str(action.get("status") or "").lower() == "failed"),
    }


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def health_summary(report: dict) -> str:
    """One line for the letter and Telegram, e.g. '4 services and Machines, 3 health problems, 2 actions (1 failed)'."""
    counts = health_counts(report)
    if not counts["rows"]:
        return "no health history in this window"
    scope = [_plural(counts["services"], "service")] if counts["services"] else []
    if counts["machines"]:
        scope.append("Machines")
    text = (f"{' and '.join(scope)}, {_plural(counts['problems'], 'health problem')}, "
            f"{_plural(counts['actions'], 'action')}")
    if counts["failed_actions"]:
        text += f" ({counts['failed_actions']} failed)"
    return text


STATUS_SUMMARY = (
    ("ok", "Without problems", "ok_seconds"),
    ("warning", "Warning", "warning_seconds"),
    ("error", "Error", "error_seconds"),
    ("unknown", "No data", "unknown_seconds"),
)
STATUS_LABELS = {"ok": "Ok", "warning": "Warning", "error": "Error", "unknown": "No data"}
ACTION_LABELS = {"restart": "Restart", "stop": "Stop", "start": "Start"}
ACTION_STATUS_LABELS = {"running": "Running", "done": "Done", "failed": "Failed"}
_LEADING_EMOJI = re.compile(r"^(?:🖥|⚙)\uFE0F?\s*")


def fmt_duration(total_seconds) -> str:
    """Same as the Health History UI: 2h 5m, 40s, 0m."""
    seconds = max(0, round(float(total_seconds or 0)))
    if seconds == 0:
        return "0m"
    if seconds < 60:
        return f"{seconds}s"
    minutes = round(seconds / 60)
    hours, rest = divmod(minutes, 60)
    return f"{hours}h {rest}m" if hours else f"{rest}m"


def span_seconds(item: dict) -> float:
    start = parse_iso(item.get("start"))
    end = parse_iso(item.get("end"))
    return (end - start).total_seconds() if start and end else 0


def card_name(value) -> str:
    """Drop the leading gear/monitor emoji the board stores on card titles."""
    return _LEADING_EMOJI.sub("", str(value or "")).strip()


def health_heading(row: dict) -> str:
    if row.get("kind") == "machines":
        return "Machines"
    title = str(row.get("title") or row.get("service") or "").strip() or "Service"
    category = str(row.get("category") or "").strip()
    return f"{title} · {category}" if category else title


def action_details(action: dict) -> list[tuple[str, str]]:
    fields = [
        ("Reason", action.get("reason")),
        ("Machine", action.get("machine_ip")),
        ("Env", action.get("env")),
        ("Error", action.get("error")),
        ("Details", action.get("details")),
    ]
    return [(label, str(value).strip()) for label, value in fields if str(value or "").strip()]


def email_text(report: dict, sections=None, formats=None) -> str:
    chosen = section_set(sections)
    counts = totals(report)
    lines = ["Allgreen daily report", f"Window: {window_label(report)}"]
    if chosen & {"checklists", "checklist_problems"}:
        lines += ["", "Checklists"]
        if "checklists" in chosen:
            lines += [f"  {TONE_LABELS[tone]}: {counts[tone]}" for tone in TONES]
        if "checklist_problems" in chosen:
            lines.append(f"  Problems: {problem_count(report)}")
    if "health" in chosen:
        lines += ["", f"Health and actions: {health_summary(report)}"]
    lines += ["", attachment_line(formats)]
    return "\n".join(lines)


def _details_line(formats) -> str:
    labels = format_labels(formats)
    if len(labels) > 1:
        return f"Details are in the {' and '.join(labels)} files."
    return f"Details are in the {labels[0]} file."


def telegram_caption(report: dict, sections=None, formats=None) -> str:
    chosen = section_set(sections)
    lines = ["Allgreen daily report", window_label(report)]
    if "checklists" in chosen:
        counts = totals(report)
        parts = ", ".join(f"{TONE_LABELS[tone].lower()} {counts[tone]}" for tone in TONES)
        lines.append(f"Checklists: {parts}.")
    if "checklist_problems" in chosen:
        lines.append(f"Problems: {problem_count(report)}.")
    if "health" in chosen:
        lines.append(f"Health and actions: {health_summary(report)}.")
    lines.append(_details_line(formats))
    return "\n".join(lines)


def email_html(report: dict, sections=None, formats=None) -> str:
    chosen = section_set(sections)
    counts = totals(report)
    cards = "".join(
        f'<td style="padding:0 6px;" width="25%">'
        f'<div style="background:{TONE_BACKGROUNDS[tone]};border-radius:12px;padding:14px 8px;text-align:center;">'
        f'<div style="font-size:28px;font-weight:700;color:{TONE_COLORS[tone]};">{counts[tone]}</div>'
        f'<div style="font-size:12px;color:{INK};letter-spacing:.04em;text-transform:uppercase;">'
        f'{TONE_LABELS[tone]}</div></div></td>'
        for tone in TONES
    )
    problems = problem_count(report)
    problem_line = (
        f'<span style="color:{TONE_COLORS["error"]};font-weight:700;">{problems}</span> '
        f'checklist problem{"" if problems == 1 else "s"} in this window.'
        if problems else "No checklist problems in this window."
    )
    health_line = f"<b>Health and actions:</b> {escape(health_summary(report))}."
    blocks = ""
    if "checklists" in chosen:
        blocks += f"""<tr><td style="padding:22px 22px 6px;">
<div style="font-size:16px;font-weight:700;color:{GREEN_DARK};margin:0 6px 12px;">Checklists</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>{cards}</tr></table>
</td></tr>
"""
    if "checklist_problems" in chosen:
        blocks += f'<tr><td style="padding:16px 28px 4px;font-size:14px;">{problem_line}</td></tr>\n'
    if "health" in chosen:
        blocks += f'<tr><td style="padding:8px 28px 4px;font-size:14px;">{health_line}</td></tr>\n'
    return f"""<!doctype html>
<html><body style="margin:0;padding:0;background:{GREEN_WASH};font-family:Helvetica,Arial,sans-serif;color:{INK};">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{GREEN_WASH};">
<tr><td align="center" style="padding:24px 12px;">
<table role="presentation" width="600" cellpadding="0" cellspacing="0"
       style="max-width:600px;background:#ffffff;border-radius:16px;overflow:hidden;border:1px solid {GREEN_PALE};">
<tr><td style="background:{GREEN};padding:22px 28px;border-bottom:4px solid {GREEN_DARK};">
<div style="font-size:22px;font-weight:700;color:#ffffff;">&#127807; Allgreen daily report</div>
<div style="font-size:13px;color:{GREEN_PALE};margin-top:4px;">{escape(window_label(report))}</div>
</td></tr>
{blocks}<tr><td style="padding:16px 28px 22px;font-size:14px;color:{MUTED};">
{escape(attachment_line(formats))}</td></tr>
<tr><td style="background:{GREEN_PALE};height:10px;border-top:3px solid {GREEN_BRIGHT};"></td></tr>
</table>
</td></tr></table>
</body></html>"""


def pdf_filename(window_end: datetime.datetime) -> str:
    return f"allgreen-daily-report-{window_end.strftime('%Y-%m-%d')}.pdf"


def html_filename(window_end: datetime.datetime) -> str:
    return f"allgreen-daily-report-{window_end.strftime('%Y-%m-%d')}.html"


def report_filename(window_end: datetime.datetime, fmt: str) -> str:
    return html_filename(window_end) if fmt == "html" else pdf_filename(window_end)


def parse_send_time(value) -> tuple[int, int] | None:
    """'HH:MM' in 00:00..23:59 → (hour, minute). Empty → None. Anything else is a validation error."""
    text = str(value or "").strip()
    if not text:
        return None
    matched = _CLOCK.match(text)
    if not matched:
        raise CoreException(message="Send time must be HH:MM, from 00:00 to 23:59")
    hour, minute = int(matched.group(1)), int(matched.group(2))
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise CoreException(message="Send time must be HH:MM, from 00:00 to 23:59")
    return hour, minute


def format_send_time(clock: tuple[int, int] | None) -> str:
    return "" if clock is None else f"{clock[0]:02d}:{clock[1]:02d}"


def slot_key(now: datetime.datetime, clock: tuple[int, int]) -> str:
    """Today's (UTC) send slot, e.g. 2026-12-22T06:00Z."""
    return f"{now.strftime('%Y-%m-%d')}T{clock[0]:02d}:{clock[1]:02d}Z"


def due_slot(now: datetime.datetime, clock: tuple[int, int] | None, last_sent_slot: str) -> str | None:
    """The slot to send now, or None.

    Today's slot is due from its minute until the end of the UTC day, unless it was
    already sent. So a process that was down at the send minute catches up later the
    same day, and a slot missed yesterday is simply skipped.
    """
    if clock is None:
        return None
    slot_time = now.replace(hour=clock[0], minute=clock[1], second=0, microsecond=0)
    if now < slot_time:
        return None
    slot = slot_key(now, clock)
    if slot == (last_sent_slot or ""):
        return None
    return slot
