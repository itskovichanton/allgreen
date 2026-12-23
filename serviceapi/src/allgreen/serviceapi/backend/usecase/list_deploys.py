from dataclasses import dataclass
from typing import Protocol

from src.mybootstrap_core_itskovichanton.metrics_export import MetricsExporter
from src.mybootstrap_core_itskovichanton.utils import calc_parallel
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.serviceapi.backend.apis.agent import Agent
from src.allgreen.serviceapi.backend.apis.replicas import Replicas
from src.allgreen.serviceapi.backend.entity.common import Machine, Deploy, healthchecks_enabled
from src.allgreen.serviceapi.backend.repo.healthcheck import HealthcheckRepo
from src.allgreen.serviceapi.backend.repo.machine import MachineRepo
from src.allgreen.serviceapi.backend.usecase.list_machines import ListMachinesUseCase


@dataclass
class DeployListing:
    deploys: list[Deploy] = None
    machines: list[Machine] = None
    envs: list[str] = None


class ListDeploysUseCase(Protocol):

    def find(self, filter: Deploy = None, with_machines: bool = True, with_healthcheck: bool = True,
             with_syslog_problems=False) -> DeployListing:
        ...

    def find_by_unit(self, sender_systemd_unit, sender_machine, light=False) -> Deploy:
        ...


@bean
class ListDeploysUseCaseImpl(ListDeploysUseCase):
    machine_repo: MachineRepo
    list_machines_uc: ListMachinesUseCase
    healthcheck_repo: HealthcheckRepo
    agent: Agent
    me: MetricsExporter
    replicas: Replicas

    def find_by_unit(self, systemd_unit, machine_ip, light=False):

        deploy = None
        if systemd_unit and machine_ip:
            if light:
                machine = self.list_machines_uc.find(filter=Machine(ip=machine_ip), use_cache=light)
                if machine:
                    machine = machine[machine_ip]
                else:
                    machine = Machine(ip=machine_ip)
                deploy = Deploy(systemd_name=systemd_unit, machine=machine)
            else:
                deploy = self.find(with_healthcheck=False,
                                   filter=Deploy(
                                       systemd_name=systemd_unit,
                                       machine=Machine(ip=machine_ip)),
                                   ).deploys
                if deploy:
                    deploy = deploy[0]

        if not deploy:
            machine = None
            if machine_ip:
                machine = self.list_machines_uc.find(filter=Machine(ip=[machine_ip]))
                if machine:
                    machine = machine[machine_ip]
            if not machine:
                machine = Machine(ip=machine_ip, name="Unknown machine", category="kg")
            deploy = Deploy(name=systemd_unit, systemd_name=systemd_unit, machine=machine)
            deploy.prepare()

        return deploy

    def find(self, filter: Deploy = None, with_machines: bool = True, with_healthcheck: bool = True,
             with_syslog_problems=False) -> DeployListing:

        if not filter:
            filter = Deploy()

        r = DeployListing(deploys=[], machines=set())

        def _get_deploys(m: Machine):
            try:
                # if m.ip != '192.168.200.56':
                #     return []
                # if m.ip == '172.20.200.40':
                #     return []
                # if m.category == "kg":  # for local tests
                #     return []
                # if m.ip != '10.60.0.49':
                #     return []
                deploys_on_machine = self.agent.get_deploys(ip=m.ip, service=filter.systemd_name)
                for dpl in deploys_on_machine:
                    dpl.machine = m
                    if with_syslog_problems:
                        dpl.problems_by_syslog = self.agent.analyze_syslog(ip=m.ip, service=dpl.systemd_name)
                    dpl.prepare()
                return deploys_on_machine
            except BaseException as ex:
                return [Deploy(machine=m, connection_error=str(ex))]

        ips = [filter.machine.ip] if (filter.machine and filter.machine.ip) else None
        machines = [
            machine for machine in self.machine_repo.list(
                Machine(env=filter.env, ip=ips, category=filter.machine.category if filter.machine else None)
            )
            if healthchecks_enabled(machine)
        ]
        for machine, deploys in calc_parallel(machines, _get_deploys).items():
            if filter.systemd_name:
                deploys = [d for d in deploys if d.systemd_name == filter.systemd_name]
            r.deploys.extend(deploys)
            if deploys and not deploys[0].connection_error:
                r.machines.add(machine.ip)

        if with_machines:
            r.machines = self.list_machines_uc.find(Machine(ip=r.machines))

        if with_healthcheck:
            healthchecks = self.healthcheck_repo.list(services=[d.systemd_name for d in r.deploys])
            if healthchecks:
                healthchecks = {hc.service_name: hc for hc in healthchecks}
                for deploy in r.deploys:
                    deploy.healthcheck_result = healthchecks.get(deploy.systemd_name)

        disabled = set(self.healthcheck_repo.get_disabled_deploys())
        for deploy in r.deploys:
            unit = deploy.systemd_name or ""
            deploy.healthcheck_enabled = unit not in disabled if unit else True

        r.envs = sorted({
            (machine.env or "").strip().lower()
            for machine in self.machine_repo.list()
            if (machine.env or "").strip()
        })
        return r
