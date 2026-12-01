from typing import Protocol

from src.mybootstrap_core_itskovichanton.orm import to_real_entity
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.serviceapi.backend.entity.common import Machine
from src.allgreen.serviceapi.backend.repo.db import DB
from src.allgreen.serviceapi.backend.repo.schema import MachineM


class MachineRepo(Protocol):

    def get(self, ip: str) -> Machine:
        ...

    def list(self, filter: Machine = None) -> list[Machine]:
        ...


@bean
class MachineRepoImpl(MachineRepo):
    db: DB

    @to_real_entity
    def get(self, ip: str) -> Machine:
        if not ip:
            return None
        return MachineM.select(MachineM).where(MachineM.ip == ip).first()

    @to_real_entity
    def list(self, filter: Machine = None) -> list[Machine]:
        m = MachineM.select(MachineM)
        if filter:
            if filter.env:
                m = m.where(MachineM.env == filter.env)
            if filter.category:
                m = m.where(MachineM.category == filter.category)
            if filter.ip:
                ips = [filter.ip] if isinstance(filter.ip, str) else filter.ip
                m = m.where(MachineM.ip << ips)
        return m
