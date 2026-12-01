import datetime
import json
from typing import Protocol

from src.mybootstrap_core_itskovichanton.orm import to_real_entity
from src.mybootstrap_core_itskovichanton.utils import to_dict_deep
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.serviceapi.backend.entity.common import MachineHealthcheckResult
from src.allgreen.serviceapi.backend.repo.db import DB
from src.allgreen.serviceapi.backend.repo.schema import MachineHealthcheckM


class MachineHealthcheckRepo(Protocol):

    def save(self, r: MachineHealthcheckResult):
        ...

    def list(self, ips: list[str] = None) -> list[MachineHealthcheckResult]:
        ...


@bean
class MachineHealthcheckRepoImpl(MachineHealthcheckRepo):
    db: DB

    @to_real_entity
    def _list(self, ips: list[str] = None) -> list[MachineHealthcheckResult]:
        r = MachineHealthcheckM.select(MachineHealthcheckM)
        if ips:
            r = r.where(MachineHealthcheckM.ip << ips)
        return r

    def list(self, ips: list[str] = None) -> list[MachineHealthcheckResult]:
        r = self._list(ips)
        if r:
            for hc in r:
                hc.machine = json.loads(hc.machine)
        return r

    def save(self, r: MachineHealthcheckResult):
        r.time = None
        payload = json.dumps(to_dict_deep(r))
        now = datetime.datetime.now()
        existing = MachineHealthcheckM.get_or_none(MachineHealthcheckM.ip == r.machine.ip)
        if existing is None:
            MachineHealthcheckM.create(ip=r.machine.ip, result=payload, time=now)
            return
        existing.result = payload
        existing.time = now
        existing.save()
