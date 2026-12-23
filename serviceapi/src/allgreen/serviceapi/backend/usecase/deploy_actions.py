import uuid
from typing import Protocol

from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException, \
    ERR_REASON_SERVER_RESPONDED_WITH_ERROR_NOT_FOUND, ERR_REASON_VALIDATION

from src.allgreen.serviceapi.backend.apis.agent import Agent, ERR_REASON_AGENT_ENDPOINT_MISSING
from src.allgreen.serviceapi.backend.deploy_action_kinds import (  # noqa: F401 (re-exported)
    DEPLOY_ACTION_EVENTS, DEPLOY_ACTION_RESTART, DEPLOY_ACTION_START, DEPLOY_ACTION_STATUS_DONE,
    DEPLOY_ACTION_STATUS_FAILED, DEPLOY_ACTION_STATUS_STARTED, DEPLOY_ACTION_STOP, DEPLOY_ACTIONS,
)
from src.allgreen.serviceapi.backend.entity.common import Deploy, Machine
from src.allgreen.serviceapi.backend.usecase.list_deploys import ListDeploysUseCase
from src.allgreen.serviceapi.common.events import event_bus

START_FALLBACK_NOTE = "Agent has no start_service; started with restart_service"


class DeployControllerUseCase(Protocol):

    def execute(self, deploy: Deploy | str, action: str, machine: Machine | str, actor: str = None, reason: str = None):
        ...


@bean
class DeployControllerUseCaseImpl(DeployControllerUseCase):
    agent: Agent
    list_deploys_uc: ListDeploysUseCase

    def execute(self, deploy: Deploy | str, action: str, machine: Machine | str, actor: str = None, reason: str = None):

        if action not in DEPLOY_ACTIONS:
            raise CoreException(message=f"Action {action} is not supported", reason=ERR_REASON_VALIDATION)

        machine_ip = machine
        if type(machine_ip) == Machine:
            machine_ip = machine.ip

        if type(machine) == str:
            machine = Machine(ip=machine_ip)

        if type(deploy) == str:
            # Stopped units drop out of find_services, but start/restart still need the unit name.
            deploy = self.list_deploys_uc.find_by_unit(deploy, machine_ip)
            if not deploy or not (deploy.systemd_name or deploy.name):
                raise CoreException(message="deploy not found", reason=ERR_REASON_SERVER_RESPONDED_WITH_ERROR_NOT_FOUND)
            machine = deploy.machine or machine
            machine_ip = getattr(machine, "ip", None) or machine_ip

        event = DEPLOY_ACTION_EVENTS[action]
        # Listeners run in their own threads, so "done" can arrive before "started".
        action_id = uuid.uuid4().hex

        event_bus.emit(event, deploy=deploy, action=action, machine=machine,
                       status=DEPLOY_ACTION_STATUS_STARTED, actor=actor, reason=reason, action_id=action_id,
                       threads=True)
        r = None
        note = ""
        try:
            if action == DEPLOY_ACTION_RESTART:
                r = self.agent.restart_service(ip=machine_ip, service=deploy.systemd_name)
            elif action == DEPLOY_ACTION_STOP:
                r = self.agent.stop_service(ip=machine_ip, service=deploy.systemd_name)
            elif action == DEPLOY_ACTION_START:
                r, note = self._start(machine_ip, deploy.systemd_name)
            event_bus.emit(event, deploy=deploy, action=action, machine=machine, status=DEPLOY_ACTION_STATUS_DONE,
                           actor=actor, reason=reason, action_id=action_id, result=r, note=note, threads=True)
        except BaseException as ex:
            event_bus.emit(event, deploy=deploy, action=action, machine=machine, status=DEPLOY_ACTION_STATUS_FAILED,
                           threads=True, err=ex, actor=actor, reason=reason, action_id=action_id, note=note)
            raise ex

        return r

    def _start(self, machine_ip: str, unit: str):
        """Agents installed before start_service existed: systemctl restart also starts an inactive unit."""
        try:
            return self.agent.start_service(ip=machine_ip, service=unit), ""
        except CoreException as ex:
            if getattr(ex, "reason", None) != ERR_REASON_AGENT_ENDPOINT_MISSING:
                raise
        return self.agent.restart_service(ip=machine_ip, service=unit), START_FALLBACK_NOTE
