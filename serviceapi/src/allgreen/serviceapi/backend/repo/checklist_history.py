"""Daily checklist snapshots. One calendar day keeps the latest state of each step."""

import datetime
from typing import Protocol

from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.serviceapi.backend.cronexp import cron_fires, previous_fire
from src.allgreen.serviceapi.backend.repo.db import DB
from src.allgreen.serviceapi.backend.repo.schema import ChecklistRunM, ChecklistStepM
from src.allgreen.serviceapi.backend.usecase.healthcheck_settings import HealthcheckSettings
from src.allgreen.serviceapi.backend.utc import as_utc_naive, iso_z, utc_now


class ChecklistHistoryRepo(Protocol):

    def save_snapshot(self, service_name: str, display_name: str, checklists: list, day: datetime.date, timezone: str = ""):
        ...

    def for_day(self, day: datetime.date) -> list[dict]:
        ...

    def current(self) -> list[dict]:
        ...


def _step_row(row: ChecklistStepM) -> dict:
    return {
        "name": row.step_name,
        "action": row.action or "",
        "kind": row.kind or "calendar",
        "expected_at": row.expected_at or "",
        "gap_hours": None if row.gap_hours is None else float(row.gap_hours),
        **({} if row.tolerance_min is None else {"late_tolerance_min": int(row.tolerance_min)}),
        "schedule": row.schedule or "",
        "due_weekday": int(row.due_weekday or 0),
        "due_day": int(row.due_day or 1),
        "due_month": int(row.due_month or 1),
        "actual_at": iso_z(row.actual_at),
        "result": row.result or "",
        "status": row.status,
        "sort": int(row.sort or 0),
    }


@bean
class ChecklistHistoryRepoImpl(ChecklistHistoryRepo):
    db: DB
    healthcheck_settings: HealthcheckSettings

    def save_snapshot(self, service_name: str, display_name: str, checklists: list, day: datetime.date, timezone: str = ""):
        service_name = (service_name or "").strip()
        if not service_name or not isinstance(checklists, list):
            return
        display_name = (display_name or service_name).strip() or service_name
        zone = (timezone or "").strip()
        if not zone:
            for card in checklists:
                if isinstance(card, dict) and str(card.get("timezone") or "").strip():
                    zone = str(card.get("timezone")).strip()
                    break
        # The host clock can still be on the previous date after the stand's
        # midnight. File the row on the stand's day so the new day does not
        # overwrite yesterday.
        if zone:
            day = stand_day(zone)
        self._ensure_timezone()
        now = utc_now()
        tolerance = self.healthcheck_settings.limit_for(
            [service_name, display_name], "checklist_late_tolerance_min")
        database = self.db.get()
        with database.atomic():
            self._replace(service_name, display_name, checklists, day, now, zone, tolerance)

    def for_day(self, day: datetime.date) -> list[dict]:
        self._ensure_timezone()
        runs = list(ChecklistRunM.select().where(ChecklistRunM.day == day))
        steps = list(ChecklistStepM.select().where(ChecklistStepM.day == day))
        by_run: dict[tuple[str, str], list] = {}
        for step in steps:
            by_run.setdefault((step.service_name, step.checklist), []).append(step)
        services: dict[str, dict] = {}
        for run in runs:
            bucket = services.setdefault(run.service_name, {
                "service": run.display_name or run.service_name,
                "service_name": run.service_name,
                "checklists": [],
            })
            if run.display_name:
                bucket["service"] = run.display_name
            zone = (run.timezone or "").strip()
            if zone and not bucket.get("timezone"):
                bucket["timezone"] = zone
            members = by_run.get((run.service_name, run.checklist), [])
            members.sort(key=lambda row: (row.sort or 0, row.step_name or ""))
            bucket["checklists"].append({
                "id": run.checklist,
                "title": run.title or "Checklist",
                "status": run.status or "waiting",
                "started_at": iso_z(run.started_at),
                "steps": self._steps_for_board(
                    run.service_name,
                    run.display_name or run.service_name,
                    run.checklist,
                    members,
                    day,
                    zone,
                ),
            })
        result = list(services.values())
        result.sort(key=lambda item: (item["service"] or "").lower())
        for item in result:
            item["checklists"].sort(key=lambda card: card["id"] or "")
        return result

    def current(self) -> list[dict]:
        """Live board: each service's snapshot for today in its own timezone.

        Until the first check of the new stand day, keep the previous snapshot
        so the board does not go empty at midnight.
        """
        host = datetime.datetime.now().date()
        found: dict[str, dict] = {}
        earlier: dict[str, tuple[datetime.date, dict]] = {}
        for shift in (-1, 0, 1):
            day = host + datetime.timedelta(days=shift)
            for group in self.for_day(day):
                name = group["service_name"]
                zone = str(group.get("timezone") or "").strip()
                if stand_day(zone) == day:
                    found[name] = group
                    continue
                prev = earlier.get(name)
                if prev is None or day > prev[0]:
                    earlier[name] = (day, group)
        for name, (_day, group) in earlier.items():
            if name not in found:
                found[name] = group
        return sorted(found.values(), key=lambda item: (item.get("service") or "").lower())

    def _ensure_timezone(self):
        if getattr(self, "_tz_ready", False):
            return
        self.db.get().execute_sql("ALTER TABLE checklist_run ADD COLUMN IF NOT EXISTS timezone text")
        self._tz_ready = True

    def _replace(self, service_name: str, display_name: str, checklists: list, day: datetime.date, now: datetime.datetime, timezone: str, tolerance_min: float):
        ids = []
        for card in checklists:
            if not isinstance(card, dict):
                continue
            checklist_id = str(card.get("id") or "").strip()
            if not checklist_id:
                continue
            ids.append(checklist_id)
            self._upsert_run(service_name, display_name, checklist_id, card, day, now, timezone)
            self._upsert_steps(service_name, checklist_id, card.get("steps") or [], day, now, timezone, tolerance_min)
        stale_runs = ChecklistRunM.delete().where(
            (ChecklistRunM.service_name == service_name) & (ChecklistRunM.day == day)
        )
        stale_steps = ChecklistStepM.delete().where(
            (ChecklistStepM.service_name == service_name) & (ChecklistStepM.day == day)
        )
        if ids:
            stale_runs = stale_runs.where(ChecklistRunM.checklist.not_in(ids))
            stale_steps = stale_steps.where(ChecklistStepM.checklist.not_in(ids))
        stale_runs.execute()
        stale_steps.execute()

    def _upsert_run(self, service_name, display_name, checklist_id, card, day, now, timezone: str):
        title = str(card.get("title") or "Checklist")
        status = str(card.get("status") or "waiting")
        started = as_utc_naive(card.get("started_at"))
        zone = (timezone or str(card.get("timezone") or "")).strip() or None
        updated = (
            ChecklistRunM
            .update(
                display_name=display_name,
                title=title,
                status=status,
                started_at=started,
                updated_at=now,
                timezone=zone,
            )
            .where(
                (ChecklistRunM.service_name == service_name)
                & (ChecklistRunM.checklist == checklist_id)
                & (ChecklistRunM.day == day)
            )
            .execute()
        )
        if updated:
            return
        ChecklistRunM.insert(
            service_name=service_name,
            display_name=display_name,
            checklist=checklist_id,
            day=day,
            title=title,
            status=status,
            started_at=started,
            updated_at=now,
            timezone=zone,
        ).execute()

    def _upsert_steps(self, service_name, checklist_id, steps, day, now, timezone: str, tolerance_min: float):
        names = []
        if not isinstance(steps, list):
            steps = []
        flat = []
        for step in steps:
            if not isinstance(step, dict):
                continue
            flat.extend(self._expand_step(service_name, checklist_id, day, step, now, timezone, tolerance_min))
        for index, step in enumerate(flat):
            name = str(step.get("name") or "").strip()
            if not name:
                continue
            names.append(name)
            self._upsert_step(service_name, checklist_id, name, step, index, day)
        if any(marker in str(item.get("name") or "") for item in flat for marker in ("@cron:", "@cal:")):
            rolled = _roll_status([str(item.get("status") or "") for item in flat])
            (
                ChecklistRunM
                .update(status=rolled)
                .where(
                    (ChecklistRunM.service_name == service_name)
                    & (ChecklistRunM.checklist == checklist_id)
                    & (ChecklistRunM.day == day)
                )
                .execute()
            )
        stale = ChecklistStepM.delete().where(
            (ChecklistStepM.service_name == service_name)
            & (ChecklistStepM.checklist == checklist_id)
            & (ChecklistStepM.day == day)
        )
        if names:
            stale = stale.where(ChecklistStepM.step_name.not_in(names))
        stale.execute()

    def _upsert_step(self, service_name, checklist_id, name, step, index, day):
        gap = step.get("gap_hours")
        try:
            gap_hours = None if gap is None or gap == "" else float(gap)
        except (TypeError, ValueError):
            gap_hours = None
        payload = {
            "action": str(step.get("action") or ""),
            "kind": str(step.get("kind") or "calendar"),
            "expected_at": str(step.get("expected_at") or ""),
            "tolerance_min": _step_tolerance_stored(step),
            "gap_hours": gap_hours,
            "schedule": str(step.get("schedule") or ""),
            "due_weekday": _num(step.get("due_weekday"), 0),
            "due_day": _num(step.get("due_day"), 1),
            "due_month": _num(step.get("due_month"), 1),
            "actual_at": as_utc_naive(step.get("actual_at")),
            "result": str(step.get("result") or ""),
            "status": str(step.get("status") or "waiting"),
            "sort": _num(step.get("sort"), index),
        }
        updated = (
            ChecklistStepM
            .update(payload)
            .where(
                (ChecklistStepM.service_name == service_name)
                & (ChecklistStepM.checklist == checklist_id)
                & (ChecklistStepM.day == day)
                & (ChecklistStepM.step_name == name)
            )
            .execute()
        )
        if updated:
            return
        ChecklistStepM.insert(
            service_name=service_name,
            checklist=checklist_id,
            day=day,
            step_name=name,
            **payload,
        ).execute()

    def _steps_for_board(self, service_name, display_name, checklist_id, members, day, timezone: str) -> list:
        """Calendar clocks become one row per upcoming occurrence, including rows saved before that split."""
        now = utc_now()
        tolerance = self.healthcheck_settings.limit_for(
            [service_name, display_name], "checklist_late_tolerance_min")
        flat = []
        for row in members:
            flat.extend(self._expand_step(
                service_name, checklist_id, day, _step_row(row), now, timezone, tolerance))
        return flat

    def _expand_step(self, service_name, checklist_id, day, step, now, timezone: str, tolerance_min: float) -> list:
        schedule = str(step.get("schedule") or "").strip()
        kind = str(step.get("kind") or "").strip()
        if schedule == "cron" or kind == "cron":
            return self._expand_cron(service_name, checklist_id, day, step, now, timezone, tolerance_min)
        if schedule in ("day", "week", "month", "year"):
            return self._expand_calendar(service_name, checklist_id, day, step, now, timezone, tolerance_min)
        if kind == "calendar" and "@cal:" not in str(step.get("name") or "") and _parse_clock(step.get("expected_at")):
            clock_step = dict(step)
            clock_step["schedule"] = "day"
            return self._expand_calendar(service_name, checklist_id, day, clock_step, now, timezone, tolerance_min)
        return self._expand_interval(service_name, checklist_id, day, step, now, timezone, tolerance_min)

    def _expand_cron(self, service_name, checklist_id, day, step, now, timezone: str, tolerance_min: float) -> list:
        """One cron moment becomes a row per fire from this day through the next week."""
        name = str(step.get("name") or "").strip()
        expression = str(step.get("cron") or "").strip()
        if not name or "@cron:" in name or not expression:
            return [step]
        local_start = datetime.datetime(day.year, day.month, day.day)
        local_end = local_start + datetime.timedelta(days=8)
        try:
            fires = cron_fires(expression, local_start, local_end, limit=_MAX_CRON_ROWS)
        except Exception:
            return [step]
        if not fires:
            return [step]
        before = fires[0] - datetime.timedelta(minutes=1)
        try:
            prev_local = previous_fire(expression, before)
        except Exception:
            prev_local = None
        fires_utc = [_wall_to_utc(item, timezone) for item in fires]
        window_start = _wall_to_utc(prev_local, timezone) if prev_local is not None else None
        seen = self._seen_cron(service_name, checklist_id, day, name)
        live_actual = as_utc_naive(step.get("actual_at"))
        live_status = str(step.get("status") or "")
        if live_actual is not None and live_status in ("success", "error"):
            seen[iso_z(live_actual)] = {
                "actual": live_actual,
                "status": live_status,
                "result": str(step.get("result") or ""),
            }
        for item in step.get("outcomes") or []:
            if not isinstance(item, dict):
                continue
            actual = as_utc_naive(item.get("at"))
            status = str(item.get("status") or "")
            if actual is None or status not in ("success", "error"):
                continue
            seen[iso_z(actual)] = {
                "actual": actual,
                "status": status,
                "result": str(item.get("result") or ""),
            }
        tolerance = datetime.timedelta(minutes=_step_tolerance(step, tolerance_min))
        rows = []
        used = set()
        for fire in fires_utc:
            matched_key = _cron_cover(seen, used, window_start, fire, tolerance)
            if matched_key is not None:
                used.add(matched_key)
                firing = seen[matched_key]
                status = firing["status"]
                result = firing["result"]
                actual = firing["actual"]
            elif fire + tolerance < now:
                status, result, actual = "overdue", "", None
            else:
                status, result, actual = "waiting", "", None
            rows.append(_cron_row(step, name, fire, status, result, actual))
            window_start = fire
        base = _num(step.get("sort"), 0) * 1000
        for index, row in enumerate(rows):
            row["sort"] = base + index
        return rows

    def _seen_cron(self, service_name, checklist_id, day, name) -> dict:
        prefix = f"{name}@cron:"
        found = {}
        query = ChecklistStepM.select().where(
            (ChecklistStepM.service_name == service_name)
            & (ChecklistStepM.checklist == checklist_id)
            & (ChecklistStepM.day == day)
            & (ChecklistStepM.step_name.startswith(prefix))
        )
        for row in query:
            actual = as_utc_naive(row.actual_at)
            if actual is None or row.status not in ("success", "error"):
                continue
            found[iso_z(actual)] = {
                "actual": actual,
                "status": "error" if row.status == "error" else "success",
                "result": row.result or "",
            }
        return found

    def _expand_calendar(self, service_name, checklist_id, day, step, now, timezone: str, tolerance_min: float) -> list:
        """One calendar moment becomes a waiting row for each occurrence through the next week."""
        name = str(step.get("name") or "").strip()
        schedule = str(step.get("schedule") or "").strip()
        if not name or "@cal:" in name or schedule not in ("day", "week", "month", "year"):
            return [step]
        clock = _parse_clock(step.get("expected_at"))
        if clock is None:
            return [step]
        horizon = day + datetime.timedelta(days=8)
        fires = _calendar_fires(
            schedule,
            clock,
            day,
            horizon,
            _num(step.get("due_weekday"), 0),
            _num(step.get("due_day"), 1),
            _num(step.get("due_month"), 1),
        )
        if not fires:
            return [step]
        fires_utc = [_wall_to_utc(item, timezone) for item in fires]
        previous = _previous_calendar_fire(schedule, clock, fires[0], step)
        window_start = _wall_to_utc(previous, timezone) if previous is not None else None
        seen = self._seen_calendar(service_name, checklist_id, day, name)
        live_actual = as_utc_naive(step.get("actual_at"))
        live_status = str(step.get("status") or "")
        if live_actual is not None and live_status in ("success", "error"):
            seen[iso_z(live_actual)] = {
                "actual": live_actual,
                "status": live_status,
                "result": str(step.get("result") or ""),
            }
        tolerance = datetime.timedelta(minutes=_step_tolerance(step, tolerance_min))
        rows = []
        used = set()
        for fire in fires_utc:
            matched_key = _cron_cover(seen, used, window_start, fire, tolerance)
            if matched_key is not None:
                used.add(matched_key)
                firing = seen[matched_key]
                status = firing["status"]
                result = firing["result"]
                actual = firing["actual"]
            elif fire + tolerance < now:
                status, result, actual = "overdue", "", None
            else:
                status, result, actual = "waiting", "", None
            rows.append(_calendar_row(step, name, fire, status, result, actual))
            window_start = fire
        base = _num(step.get("sort"), 0) * 1000
        for index, row in enumerate(rows):
            row["sort"] = base + index
        return rows

    def _seen_calendar(self, service_name, checklist_id, day, name) -> dict:
        prefix = f"{name}@cal:"
        found = {}
        query = ChecklistStepM.select().where(
            (ChecklistStepM.service_name == service_name)
            & (ChecklistStepM.checklist == checklist_id)
            & (ChecklistStepM.day == day)
            & (ChecklistStepM.step_name.startswith(prefix))
        )
        for row in query:
            actual = as_utc_naive(row.actual_at)
            if actual is None or row.status not in ("success", "error"):
                continue
            found[iso_z(actual)] = {
                "actual": actual,
                "status": "error" if row.status == "error" else "success",
                "result": row.result or "",
            }
        return found

    def _expand_interval(self, service_name, checklist_id, day, step, now, timezone: str, tolerance_min: float) -> list:
        """Turn one interval moment into a row per firing plus the deadlines still ahead today.

        A gap under half an hour only keeps the firings we have actually seen and the next deadline.
        A wider gap also fills every later window up to the end of the stand's day.
        """
        name = str(step.get("name") or "").strip()
        if not name or "@at:" in name or "@due:" in name or "@cron:" in name:
            return [step]
        schedule = str(step.get("schedule") or "").strip()
        kind = str(step.get("kind") or "")
        try:
            gap_hours = float(step.get("gap_hours") or 0)
        except (TypeError, ValueError):
            gap_hours = 0
        if schedule or kind != "interval" or gap_hours <= 0 or gap_hours >= 24:
            return [step]
        actual = as_utc_naive(step.get("actual_at"))
        if actual is None:
            return [step]

        gap = datetime.timedelta(hours=gap_hours)
        live = str(step.get("status") or "waiting")
        seen = self._seen_firings(service_name, checklist_id, day, name)
        seen[iso_z(actual)] = {
            "actual": actual,
            "status": "error" if live == "error" else "success",
            "result": str(step.get("result") or ""),
        }
        firings = sorted(seen.values(), key=lambda item: item["actual"])
        if len(firings) > _MAX_INTERVAL_ROWS:
            firings = firings[-_MAX_INTERVAL_ROWS:]

        deadlines = _interval_deadlines(actual, gap, gap_hours, day, timezone)
        rows = []
        for firing in firings:
            rows.append(_interval_row(step, name, "@at:", firing["actual"], firing["status"], firing["result"], firing["actual"]))
        for due in deadlines:
            if _firing_covers(firings, due, gap):
                continue
            grace = datetime.timedelta(minutes=_step_tolerance(step, tolerance_min))
            if live == "overdue" and due + grace < now:
                status = "overdue"
            else:
                status = "waiting"
            rows.append(_interval_row(step, name, "@due:", due, status, "", None))
        rows.sort(key=lambda item: as_utc_naive(item.get("expected_at")) or datetime.datetime.max)
        base = _num(step.get("sort"), 0) * 1000
        for index, row in enumerate(rows):
            row["sort"] = base + index
        return rows

    def _seen_firings(self, service_name, checklist_id, day, name) -> dict:
        prefix = f"{name}@at:"
        found = {}
        query = ChecklistStepM.select().where(
            (ChecklistStepM.service_name == service_name)
            & (ChecklistStepM.checklist == checklist_id)
            & (ChecklistStepM.day == day)
            & (ChecklistStepM.step_name.startswith(prefix))
        )
        for row in query:
            stamp = row.step_name[len(prefix):]
            actual = as_utc_naive(stamp) or row.actual_at
            if actual is None:
                continue
            found[iso_z(actual)] = {
                "actual": actual,
                "status": "error" if row.status == "error" else "success",
                "result": row.result or "",
            }
        return found


def _interval_deadlines(actual, gap, gap_hours: float, day, timezone: str) -> list:
    nxt = actual + gap
    if gap_hours < 0.5:
        return [nxt]
    end = _day_end_utc(day, timezone)
    deadlines = []
    cursor = nxt
    guard = 0
    while cursor <= end and guard < 500:
        deadlines.append(cursor)
        cursor += gap
        guard += 1
    if len(deadlines) > _MAX_INTERVAL_ROWS:
        deadlines = deadlines[-_MAX_INTERVAL_ROWS:]
    if not deadlines:
        deadlines = [nxt]
    return deadlines


def _firing_covers(firings, due, gap) -> bool:
    for firing in firings:
        happened = firing["actual"]
        if due - gap < happened <= due + datetime.timedelta(seconds=1):
            return True
    return False


def _interval_row(step, name, marker, stamp, status, result, actual) -> dict:
    row = dict(step)
    row["name"] = f"{name}{marker}{iso_z(stamp)}"
    row["kind"] = "interval"
    row["schedule"] = ""
    row["expected_at"] = iso_z(stamp) or ""
    row["actual_at"] = iso_z(actual) if actual is not None else None
    row["status"] = status
    row["result"] = result
    if not str(row.get("action") or "").strip():
        row["action"] = name
    return row


def stand_day(zone: str) -> datetime.date:
    """Calendar day the stand is on now. Without a zone, the host's day."""
    text = (zone or "").strip()
    if text:
        try:
            from zoneinfo import ZoneInfo
            return datetime.datetime.now(ZoneInfo(text)).date()
        except Exception:
            pass
    return datetime.datetime.now().astimezone().date()


def _day_end_utc(day: datetime.date, tz: str) -> datetime.datetime:
    """Naive UTC instant of the next calendar midnight in the stand zone."""
    start = datetime.datetime(day.year, day.month, day.day) + datetime.timedelta(days=1)
    offset = _fixed_offset_minutes(tz)
    if offset is not None:
        return start - datetime.timedelta(minutes=offset)
    zone = (tz or "").strip()
    if zone:
        try:
            from zoneinfo import ZoneInfo
            local = start.replace(tzinfo=ZoneInfo(zone))
            return local.astimezone(datetime.timezone.utc).replace(tzinfo=None)
        except Exception:
            pass
    # No stand zone: the snapshot day is the platform host's calendar day.
    host = datetime.datetime.now().astimezone().tzinfo
    local = start.replace(tzinfo=host)
    return local.astimezone(datetime.timezone.utc).replace(tzinfo=None)


def _fixed_offset_minutes(tz: str):
    raw = (tz or "").strip()
    if len(raw) < 5 or raw[0] not in "+-" or raw[3] != ":":
        return None
    try:
        sign = 1 if raw[0] == "+" else -1
        hours = int(raw[1:3])
        minutes = int(raw[4:6])
    except ValueError:
        return None
    return sign * (hours * 60 + minutes)


_MAX_INTERVAL_ROWS = 48
# Seven days of half-hour fires. A tighter cron stops once this many rows exist.
_MAX_CRON_ROWS = 336


def _roll_status(statuses: list) -> str:
    """Same order as a checklist card: error, then overdue, then done, then running."""
    if any(item == "error" for item in statuses):
        return "error"
    if any(item == "overdue" for item in statuses):
        return "overdue"
    if statuses and all(item == "success" for item in statuses):
        return "done"
    if any(item == "success" for item in statuses):
        return "running"
    return "waiting"


def _cron_cover(seen: dict, used: set, start, fire, tolerance):
    """The recorded send that closes this fire, if one is still unused."""
    best_key = None
    best = None
    for key, item in seen.items():
        if key in used:
            continue
        actual = item["actual"]
        if start is not None and actual <= start:
            continue
        if actual <= fire + tolerance:
            if best is None or actual > best["actual"]:
                best_key = key
                best = item
    return best_key


def _parse_clock(value) -> datetime.time | None:
    parts = str(value or "").strip().split(":")
    if len(parts) not in (2, 3):
        return None
    try:
        nums = [int(part) for part in parts]
    except ValueError:
        return None
    hour, minute = nums[0], nums[1]
    second = nums[2] if len(nums) == 3 else 0
    if not (0 <= hour <= 23 and 0 <= minute <= 59 and 0 <= second <= 59):
        return None
    return datetime.time(hour, minute, second)


def _calendar_fires(schedule: str, clock: datetime.time, start: datetime.date, end: datetime.date, weekday: int, dom: int, month: int) -> list:
    """Wall-time occurrences in ``[start, end)``."""
    fires = []
    day = start
    while day < end:
        if _calendar_matches(schedule, day, weekday, dom, month):
            fires.append(datetime.datetime.combine(day, clock))
        day += datetime.timedelta(days=1)
    return fires


def _calendar_matches(schedule: str, day: datetime.date, weekday: int, dom: int, month: int) -> bool:
    if schedule == "day":
        return True
    if schedule == "week":
        return day.weekday() == int(weekday)
    if schedule == "month":
        last = _month_length(day.year, day.month)
        return day.day == min(max(int(dom), 1), last)
    if schedule == "year":
        due_month = min(max(int(month), 1), 12)
        if day.month != due_month:
            return False
        last = _month_length(day.year, due_month)
        return day.day == min(max(int(dom), 1), last)
    return False


def _month_length(year: int, month: int) -> int:
    if month == 12:
        nxt = datetime.date(year + 1, 1, 1)
    else:
        nxt = datetime.date(year, month + 1, 1)
    return (nxt - datetime.timedelta(days=1)).day


def _previous_calendar_fire(schedule: str, clock: datetime.time, fire: datetime.datetime, step: dict) -> datetime.datetime | None:
    """The occurrence immediately before ``fire``, so a send closes only its own slot."""
    start = fire.date() - datetime.timedelta(days=370)
    fires = _calendar_fires(
        schedule,
        clock,
        start,
        fire.date(),
        _num(step.get("due_weekday"), 0),
        _num(step.get("due_day"), 1),
        _num(step.get("due_month"), 1),
    )
    return fires[-1] if fires else None


def _calendar_row(step, name, stamp, status, result, actual) -> dict:
    row = dict(step)
    row["name"] = f"{name}@cal:{iso_z(stamp)}"
    row["kind"] = "calendar"
    row["schedule"] = ""
    row["expected_at"] = iso_z(stamp) or ""
    row["actual_at"] = iso_z(actual) if actual is not None else None
    row["status"] = status
    row["result"] = result if status in ("success", "error") else ""
    if not str(row.get("action") or "").strip():
        row["action"] = name
    return row


def _cron_row(step, name, stamp, status, result, actual) -> dict:
    row = dict(step)
    row.pop("cron", None)
    row.pop("outcomes", None)
    row["name"] = f"{name}@cron:{iso_z(stamp)}"
    row["kind"] = "calendar"
    row["schedule"] = ""
    row["expected_at"] = iso_z(stamp) or ""
    row["actual_at"] = iso_z(actual) if actual is not None else None
    row["status"] = status
    row["result"] = result if status in ("success", "error") else ""
    if not str(row.get("action") or "").strip():
        row["action"] = name
    return row


def _wall_to_utc(local: datetime.datetime, tz: str) -> datetime.datetime:
    """Naive UTC for a naive wall time in the stand zone."""
    offset = _fixed_offset_minutes(tz)
    if offset is not None:
        return local - datetime.timedelta(minutes=offset)
    zone = (tz or "").strip()
    if zone:
        try:
            from zoneinfo import ZoneInfo
            aware = local.replace(tzinfo=ZoneInfo(zone))
            return aware.astimezone(datetime.timezone.utc).replace(tzinfo=None)
        except Exception:
            pass
    host = datetime.datetime.now().astimezone().tzinfo
    aware = local.replace(tzinfo=host)
    return aware.astimezone(datetime.timezone.utc).replace(tzinfo=None)


def _num(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _step_tolerance_stored(step: dict):
    """Minutes stored on the step, or None when the service did not send one."""
    if not isinstance(step, dict) or "late_tolerance_min" not in step:
        return None
    raw = step.get("late_tolerance_min")
    if raw is None or raw == "":
        return None
    try:
        minutes = int(round(float(raw)))
    except (TypeError, ValueError):
        return None
    return min(1440, max(0, minutes))


def _step_tolerance(step: dict, fallback: float) -> float:
    """The moment's own tolerance, or the service setting when the moment has none."""
    stored = _step_tolerance_stored(step)
    if stored is None:
        try:
            return max(0.0, float(fallback or 0))
        except (TypeError, ValueError):
            return 0.0
    return float(stored)
