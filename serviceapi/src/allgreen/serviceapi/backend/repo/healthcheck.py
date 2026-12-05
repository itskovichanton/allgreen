import json
from datetime import datetime
from typing import Protocol

from src.mybootstrap_core_itskovichanton.orm import to_real_entity
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException

from src.allgreen.serviceapi.backend.entity.common import HealthcheckResult
from src.allgreen.serviceapi.backend.repo.db import DB
from src.allgreen.serviceapi.backend.repo.schema import HealthcheckM


class HealthcheckRepo(Protocol):

    def save(self, r: HealthcheckResult):
        ...

    def list(self, services: list[str] = None) -> list[HealthcheckResult]:
        ...

    def find_by_service_name(self, service_name: str) -> HealthcheckResult | None:
        ...

    def get_disabled_deploys(self):
        ...

    def set_disabled(self, service_name: str, disabled: bool) -> bool:
        ...


@bean
class HealthcheckRepoImpl(HealthcheckRepo):
    db: DB

    def get_disabled_deploys(self) -> list[str]:
        return [x.service_name for x in HealthcheckM.select(HealthcheckM.service_name).where(HealthcheckM.disabled)]

    def set_disabled(self, service_name: str, disabled: bool) -> bool:
        service_name = (service_name or "").strip()
        if not service_name:
            raise CoreException(message="Unknown service")
        from src.allgreen.serviceapi.backend.repo.schema import database

        flag = bool(disabled)
        try:
            updated = (
                HealthcheckM.update(disabled=flag)
                .where(HealthcheckM.service_name == service_name)
                .execute()
            )
        except Exception:
            if not database.is_closed():
                database.rollback()
            updated = (
                HealthcheckM.update(disabled=flag)
                .where(HealthcheckM.service_name == service_name)
                .execute()
            )
        if updated or not flag:
            return flag
        row = HealthcheckM()
        row.service_name = service_name
        row.result = "{}"
        row.time = datetime.now()
        row.disabled = True
        row.sentry_project_id = 0
        row.sentry_key = ""
        row.time_treshold_min = 0
        row.ignore_by_substr = ""
        try:
            row.save(force_insert=True)
        except Exception:
            if not database.is_closed():
                database.rollback()
            HealthcheckM.update(disabled=True).where(HealthcheckM.service_name == service_name).execute()
        return True

    @to_real_entity
    def _list(self, services: list[str] = None) -> list[HealthcheckResult]:
        r = HealthcheckM.select(HealthcheckM)
        if services:
            r = r.where(HealthcheckM.service_name << services)
        return r

    def list(self, services: list[str] = None) -> list[HealthcheckResult]:
        r = self._list(services)
        if r:
            for hc in r:
                hc.result = json.loads(hc.result)
        return r

    def find_by_service_name(self, service_name: str) -> HealthcheckResult | None:
        if not service_name:
            return None
        found = self.list([service_name])
        return found[0] if found else None

    def save(self, r: HealthcheckResult):
        from src.allgreen.serviceapi.backend.repo.schema import database

        payload = {
            "result": json.dumps(r.result),
            "time": r.time or datetime.now(),
        }
        if r.sentry_project_id is not None:
            payload["sentry_project_id"] = r.sentry_project_id
        if r.sentry_key:
            payload["sentry_key"] = r.sentry_key
        try:
            updated = HealthcheckM.update(payload).where(HealthcheckM.service_name == r.service_name).execute()
        except Exception:
            # A prior failure on this connection leaves Postgres in an aborted
            # transaction; clear it so machine healthchecks can keep running.
            if not database.is_closed():
                database.rollback()
            updated = HealthcheckM.update(payload).where(HealthcheckM.service_name == r.service_name).execute()
        if updated:
            return
        m = HealthcheckM()
        m.result = payload["result"]
        m.time = payload["time"]
        m.service_name = r.service_name
        # NOT NULL columns in the live table; Peewee would otherwise insert null.
        m.disabled = False
        m.sentry_project_id = r.sentry_project_id if r.sentry_project_id is not None else 0
        m.sentry_key = r.sentry_key or ""
        m.time_treshold_min = 0
        m.ignore_by_substr = ""
        try:
            m.save(force_insert=True)
        except Exception:
            if not database.is_closed():
                database.rollback()
            HealthcheckM.update(payload).where(HealthcheckM.service_name == r.service_name).execute()

    # @to_real_entity
    # def list(self, env: str = None) -> list[Machine]:
    #     m = MachineM.select(MachineM)
    #     if env:
    #         m = m.where(MachineM.env == env)
    #     return m
