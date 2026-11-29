from dataclasses import dataclass
from typing import Protocol

from src.mybootstrap_core_itskovichanton.utils import calc_parallel, singleton
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.serviceapi.backend.apis.agent import Agent
from src.allgreen.serviceapi.backend.entity.common import MachineInfo, Machine
from src.allgreen.serviceapi.backend.repo.machine import MachineRepo


@dataclass
class WithMachinesOptions:
    enrich: bool = True
    with_health: bool = True


class ListMachinesUseCase(Protocol):

    def find(self, filter: Machine = None, use_cache=False) -> dict[str, Machine]:
        ...


@bean
class ListMachinesUseCaseImpl(ListMachinesUseCase):
    agent: Agent
    machine_repo: MachineRepo

    def find(self, filter: Machine = None, use_cache=False) -> dict[str, Machine]:

        def _get_machine_info(ip):
            try:
                return self.agent.get_machine_info(ip)
            except BaseException as ex:
                return MachineInfo(available=False, ip=ip, connection_error=str(ex))

        machines = self.machine_repo.list(filter)
        machines = [x for x in machines]
        ips = [x.ip for x in machines]
        if use_cache:
            _get_machine_info = singleton()(_get_machine_info)
        machine_infos = calc_parallel(ips, _get_machine_info)

        for machine in machines:
            machine.info = machine_infos[machine.ip]

        return {x.ip: x for x in machines}
