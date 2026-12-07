from typing import Protocol

from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException, \
    ERR_REASON_SERVER_RESPONDED_WITH_ERROR_NOT_FOUND, ERR_REASON_VALIDATION

from src.allgreen.serviceapi.backend.apis.agent import Agent
from src.allgreen.serviceapi.backend.entity.common import Deploy, Machine
from src.allgreen.serviceapi.backend.usecase.list_deploys import ListDeploysUseCase
from src.allgreen.serviceapi.common.events import event_bus, EVENT_DEPLOY_RESTARTED, EVENT_DEPLOY_STOPPED

DEPLOY_ACTION_RESTART = "restart"
DEPLOY_ACTION_STOP = "stop"

DEPLOY_ACTION_STATUS_STARTED = "started"
DEPLOY_ACTION_STATUS_DONE = "done"
DEPLOY_ACTION_STATUS_FAILED = "failed"


class DeployControllerUseCase(Protocol):

    def execute(self, deploy: Deploy | str, action: str, machine: Machine | str, actor: str = None, reason: str = None):
        ...


@bean
class DeployControllerUseCaseImpl(DeployControllerUseCase):
    agent: Agent
    list_deploys_uc: ListDeploysUseCase

    def execute(self, deploy: Deploy | str, action: str, machine: Machine | str, actor: str = None, reason: str = None):

        if action not in (DEPLOY_ACTION_RESTART, DEPLOY_ACTION_STOP):
            raise CoreException(message=f"Action {action} is not supported", reason=ERR_REASON_VALIDATION)

        machine_ip = machine
        if type(machine_ip) == Machine:
            machine_ip = machine.ip

        if type(machine) == str:
            machine = Machine(ip=machine_ip)

        if type(deploy) == str:
            deploys = self.list_deploys_uc.find(Deploy(systemd_name=deploy, machine=machine), with_machines=True,
                                                with_healthcheck=False).deploys
            if len(deploys) == 0:
                raise CoreException(message="deploy not found", reason=ERR_REASON_SERVER_RESPONDED_WITH_ERROR_NOT_FOUND)
            deploy = deploys[0]
            machine = deploy.machine

        event = EVENT_DEPLOY_RESTARTED if action == DEPLOY_ACTION_RESTART else EVENT_DEPLOY_STOPPED

        event_bus.emit(event, deploy=deploy, action=action, machine=machine,
                       status=DEPLOY_ACTION_STATUS_STARTED, actor=actor, reason=reason, threads=True)
        r = None
        try:
            if action == DEPLOY_ACTION_RESTART:
                r = self.agent.restart_service(ip=machine_ip, service=deploy.systemd_name)
            elif action == DEPLOY_ACTION_STOP:
                r = self.agent.stop_service(ip=machine_ip, service=deploy.systemd_name)
            event_bus.emit(event, deploy=deploy, action=action, machine=machine, status=DEPLOY_ACTION_STATUS_DONE,
                           actor=actor, reason=reason, threads=True)
        except BaseException as ex:
            event_bus.emit(event, deploy=deploy, action=action, machine=machine, status=DEPLOY_ACTION_STATUS_FAILED,
                           threads=True, err=ex, actor=actor, reason=reason)
            raise ex

        return r
