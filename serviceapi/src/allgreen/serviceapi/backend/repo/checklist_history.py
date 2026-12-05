"""Daily checklist snapshots. One calendar day keeps the latest state of each step."""

import datetime
from typing import Protocol

from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.serviceapi.backend.repo.db import DB
from src.allgreen.serviceapi.backend.repo.schema import ChecklistRunM, ChecklistStepM


class ChecklistHistoryRepo(Protocol):

    def save_snapshot(self, service_name: str, display_name: str, checklists: list, day: datetime.date):
        ...

    def for_day(self, day: datetime.date) -> list[dict]:
        ...


def _as_dt(value):
    if value is None or value == "":
        return None
    if isinstance(value, datetime.datetime):
        return value.replace(tzinfo=None) if value.tzinfo else value
    try:
        parsed = datetime.datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return parsed.replace(tzinfo=None) if parsed.tzinfo else parsed


def _iso(value: datetime.datetime | None) -> str | None:
    if value is None:
        return None
    return value.replace(microsecond=0).isoformat()


def _step_row(row: ChecklistStepM) -> dict:
    return {
        "name": row.step_name,
        "action": row.action or "",
        "kind": row.kind or "calendar",
        "expected_at": row.expected_at or "",
        "tolerance_min": int(row.tolerance_min or 0),
        "gap_hours": None if row.gap_hours is None else float(row.gap_hours),
        "schedule": row.schedule or "",
        "due_weekday": int(row.due_weekday or 0),
        "due_day": int(row.due_day or 1),
        "due_month": int(row.due_month or 1),
        "actual_at": _iso(row.actual_at),
        "result": row.result or "",
        "status": row.status,
        "sort": int(row.sort or 0),
    }


@bean
class ChecklistHistoryRepoImpl(ChecklistHistoryRepo):
    db: DB

    def save_snapshot(self, service_name: str, display_name: str, checklists: list, day: datetime.date):
        service_name = (service_name or "").strip()
        if not service_name or not isinstance(checklists, list):
            return
        display_name = (display_name or service_name).strip() or service_name
        now = datetime.datetime.now()
        database = self.db.get()
        with database.atomic():
            self._replace(service_name, display_name, checklists, day, now)

    def for_day(self, day: datetime.date) -> list[dict]:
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
            members = by_run.get((run.service_name, run.checklist), [])
            members.sort(key=lambda row: (row.sort or 0, row.step_name or ""))
            bucket["checklists"].append({
                "id": run.checklist,
                "title": run.title or "Checklist",
                "status": run.status or "waiting",
                "started_at": _iso(run.started_at),
                "steps": [_step_row(row) for row in members],
            })
        result = list(services.values())
        result.sort(key=lambda item: (item["service"] or "").lower())
        for item in result:
            item["checklists"].sort(key=lambda card: card["id"] or "")
        return result

    def _replace(self, service_name: str, display_name: str, checklists: list, day: datetime.date, now: datetime.datetime):
        ids = []
        for card in checklists:
            if not isinstance(card, dict):
                continue
            checklist_id = str(card.get("id") or "").strip()
            if not checklist_id:
                continue
            ids.append(checklist_id)
            self._upsert_run(service_name, display_name, checklist_id, card, day, now)
            self._upsert_steps(service_name, checklist_id, card.get("steps") or [], day)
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

    def _upsert_run(self, service_name, display_name, checklist_id, card, day, now):
        title = str(card.get("title") or "Checklist")
        status = str(card.get("status") or "waiting")
        started = _as_dt(card.get("started_at"))
        updated = (
            ChecklistRunM
            .update(
                display_name=display_name,
                title=title,
                status=status,
                started_at=started,
                updated_at=now,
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
        ).execute()

    def _upsert_steps(self, service_name, checklist_id, steps, day):
        names = []
        if not isinstance(steps, list):
            steps = []
        for index, step in enumerate(steps):
            if not isinstance(step, dict):
                continue
            name = str(step.get("name") or "").strip()
            if not name:
                continue
            names.append(name)
            self._upsert_step(service_name, checklist_id, name, step, index, day)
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
        try:
            tolerance = int(step.get("tolerance_min") or 0)
        except (TypeError, ValueError):
            tolerance = 0
        payload = {
            "action": str(step.get("action") or ""),
            "kind": str(step.get("kind") or "calendar"),
            "expected_at": str(step.get("expected_at") or ""),
            "tolerance_min": tolerance,
            "gap_hours": gap_hours,
            "schedule": str(step.get("schedule") or ""),
            "due_weekday": _num(step.get("due_weekday"), 0),
            "due_day": _num(step.get("due_day"), 1),
            "due_month": _num(step.get("due_month"), 1),
            "actual_at": _as_dt(step.get("actual_at")),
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


def _num(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default
