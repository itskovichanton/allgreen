import json
from datetime import datetime
from typing import Protocol

from src.mybootstrap_core_itskovichanton.orm import to_real_entity
from src.mybootstrap_ioc_itskovichanton.ioc import bean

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


@bean
class HealthcheckRepoImpl(HealthcheckRepo):
    db: DB

    def get_disabled_deploys(self) -> list[str]:
        return [x.service_name for x in HealthcheckM.select(HealthcheckM.service_name).where(HealthcheckM.disabled)]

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
        payload = {
            "result": json.dumps(r.result),
            "time": r.time or datetime.now(),
        }
        if r.sentry_project_id is not None:
            payload["sentry_project_id"] = r.sentry_project_id
        if r.sentry_key:
            payload["sentry_key"] = r.sentry_key
        updated = HealthcheckM.update(payload).where(HealthcheckM.service_name == r.service_name).execute()
        if updated:
            return
        m = HealthcheckM()
        m.result = payload["result"]
        m.time = payload["time"]
        m.service_name = r.service_name
        if r.sentry_project_id is not None:
            m.sentry_project_id = r.sentry_project_id
        if r.sentry_key:
            m.sentry_key = r.sentry_key
        try:
            m.save(force_insert=True)
        except:
            HealthcheckM.update(payload).where(HealthcheckM.service_name == r.service_name).execute()

    # @to_real_entity
    # def list(self, env: str = None) -> list[Machine]:
    #     m = MachineM.select(MachineM)
    #     if env:
    #         m = m.where(MachineM.env == env)
    #     return m
