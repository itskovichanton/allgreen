"""Calendar-day health journal built from stored card status events. No database access here."""

from __future__ import annotations

import datetime
from zoneinfo import ZoneInfo

from src.allgreen.serviceapi.backend.utc import as_utc_naive, iso_z

STATUS_OK = "ok"
STATUS_WARNING = "warning"
STATUS_ERROR = "error"
STATUS_GONE = "gone"
STATUS_UNKNOWN = "unknown"

_RANK = {STATUS_OK: 1, STATUS_WARNING: 2, STATUS_ERROR: 3}


def card_status(has_error: bool, has_warning: bool) -> str:
    """Same tone as the board card: a warning flag wins over the error flag."""
    if has_warning:
        return STATUS_WARNING
    if has_error:
        return STATUS_ERROR
    return STATUS_OK


def day_window(day: datetime.date, zone: ZoneInfo) -> tuple[datetime.datetime, datetime.datetime]:
    """Naive UTC bounds of the calendar day in ``zone``: [local midnight, next local midnight)."""
    start = datetime.datetime.combine(day, datetime.time(), tzinfo=zone)
    end = datetime.datetime.combine(day + datetime.timedelta(days=1), datetime.time(), tzinfo=zone)
    return _naive_utc(start), _naive_utc(end)


def observed_end_for(window_start: datetime.datetime, window_end: datetime.datetime,
                     now: datetime.datetime) -> datetime.datetime:
    """Today ends at now, a past day at its end, a future day has nothing observed."""
    return min(max(now, window_start), window_end)


def build_journal(events: list[dict], window_start: datetime.datetime, window_end: datetime.datetime,
                  observed_end: datetime.datetime) -> dict:
    """Service bar, per-status seconds and problem rows for one day.

    ``events`` holds every event of the matching cards inside the window plus each card's
    last event before ``window_start``. Each event is a dict with ``card_key``, ``name``,
    ``status``, ``message`` and ``at`` (naive UTC).
    """
    observed_end = min(max(observed_end, window_start), window_end)
    intervals = _card_intervals(events, window_start, observed_end)
    segments = _service_segments(intervals, window_start, window_end, observed_end)
    seconds = {STATUS_OK: 0, STATUS_WARNING: 0, STATUS_ERROR: 0, STATUS_UNKNOWN: 0}
    for start, end, status in segments:
        seconds[status] += int((end - start).total_seconds())
    problems = [
        {
            "card_key": item["card_key"],
            "name": item["name"],
            "status": item["status"],
            "start": iso_z(item["start"]),
            "end": iso_z(item["end"]),
            "message": item["message"],
        }
        for item in sorted(intervals, key=lambda row: (row["start"], row["card_key"]))
        if item["status"] in (STATUS_WARNING, STATUS_ERROR)
    ]
    return {
        "window_start": iso_z(window_start),
        "window_end": iso_z(window_end),
        "observed_end": iso_z(observed_end),
        "ok_seconds": seconds[STATUS_OK],
        "warning_seconds": seconds[STATUS_WARNING],
        "error_seconds": seconds[STATUS_ERROR],
        "unknown_seconds": seconds[STATUS_UNKNOWN],
        "segments": [{"status": status, "start": iso_z(start), "end": iso_z(end)} for start, end, status in segments],
        "problems": problems,
    }


def build_actions(rows: list[dict], window_start: datetime.datetime,
                  observed_end: datetime.datetime) -> list[dict]:
    """Restart / stop / start rows clipped to [window_start, observed_end].

    Each row has ``started_at`` and ``finished_at`` (naive UTC, ``finished_at`` is None while
    running). A running action ends at ``observed_end`` and keeps its running status.
    """
    result = []
    for row in rows or []:
        started = as_utc_naive(row.get("started_at"))
        finished = as_utc_naive(row.get("finished_at"))
        if started is None or started >= observed_end:
            continue
        if finished is not None and (finished <= window_start or finished < started):
            continue
        start = max(started, window_start)
        end = min(finished if finished is not None else observed_end, observed_end)
        result.append({
            "id": row.get("id"),
            "action": str(row.get("action") or ""),
            "status": str(row.get("status") or ""),
            "name": str(row.get("name") or row.get("service") or ""),
            "start": iso_z(start),
            "end": iso_z(max(end, start)),
            "actor": str(row.get("actor") or ""),
            "reason": str(row.get("reason") or ""),
            "machine_ip": str(row.get("machine_ip") or ""),
            "systemd_name": str(row.get("systemd_name") or ""),
            "env": str(row.get("env") or ""),
            "error": str(row.get("error") or ""),
            "details": str(row.get("details") or ""),
            "_sort": (start, row.get("id") or 0),
        })
    result.sort(key=lambda item: item["_sort"])
    for item in result:
        item.pop("_sort")
    return result


def _card_intervals(events: list[dict], window_start, observed_end) -> list[dict]:
    """Per card, the clipped spans it spent in ok/warning/error. A gone card contributes nothing."""
    by_card: dict[str, list[dict]] = {}
    for event in events or []:
        at = as_utc_naive(event.get("at"))
        key = str(event.get("card_key") or "")
        if at is None or not key:
            continue
        by_card.setdefault(key, []).append({**event, "at": at})
    result = []
    for key, rows in by_card.items():
        rows.sort(key=lambda row: (row["at"], row.get("id") or 0))
        open_span = None
        for index, row in enumerate(rows):
            status = str(row.get("status") or "")
            nxt = rows[index + 1]["at"] if index + 1 < len(rows) else observed_end
            if status not in _RANK:
                open_span = None
                continue
            start = max(row["at"], window_start)
            end = min(nxt, observed_end)
            if open_span is not None and open_span["status"] == status and open_span["end"] >= start:
                open_span["end"] = max(open_span["end"], end)
                continue
            if end <= start:
                open_span = None
                continue
            open_span = {
                "card_key": key,
                "name": str(row.get("name") or ""),
                "status": status,
                "message": str(row.get("message") or ""),
                "start": start,
                "end": end,
            }
            result.append(open_span)
    return result


def _service_segments(intervals: list[dict], window_start, window_end, observed_end) -> list[tuple]:
    points = {window_start, observed_end}
    for item in intervals:
        points.add(item["start"])
        points.add(item["end"])
    ordered = sorted(point for point in points if window_start <= point <= observed_end)
    segments: list[list] = []
    for start, end in zip(ordered, ordered[1:]):
        if end <= start:
            continue
        worst = 0
        for item in intervals:
            if item["start"] <= start and item["end"] >= end:
                worst = max(worst, _RANK[item["status"]])
        status = next((name for name, rank in _RANK.items() if rank == worst), STATUS_UNKNOWN)
        _append(segments, start, end, status)
    if observed_end < window_end:
        _append(segments, observed_end, window_end, STATUS_UNKNOWN)
    return [tuple(item) for item in segments]


def _append(segments: list[list], start, end, status: str):
    if segments and segments[-1][2] == status and segments[-1][1] == start:
        segments[-1][1] = end
        return
    segments.append([start, end, status])


def _naive_utc(value: datetime.datetime) -> datetime.datetime:
    return value.astimezone(datetime.timezone.utc).replace(tzinfo=None)
