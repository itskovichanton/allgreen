from typing import Protocol

from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_pyauth_itskovichanton.entities import Session
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction

from src.allgreen.adminapi.backend.apis.service_api import ServiceApi
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException

from src.allgreen.adminapi.backend.entity.common import (
    Deploy,
    Machine,
    USER_PERMISSION_OPERATE_DEPLOYS,
    USER_PERMISSION_SERVICE_ACTIONS,
)
from src.allgreen.adminapi.backend.repo.service import ServiceRepo
from src.allgreen.adminapi.backend.usecase.check_account_permission import CheckAccountPermissionUseCase
from src.allgreen.adminapi.backend.usecase.machine_duty import actor_name


class ExecuteDeployActionUseCase(Protocol):

    def execute(self, session: Session, deploy: Deploy | str, action: str, machine: Machine | str):
        ...


@bean
class ExecuteDeployActionUseCaseImpl(ExecuteDeployActionUseCase):
    check_permissions_uc: CheckAccountPermissionUseCase
    get_user_action: GetUserAction
    service_api: ServiceApi
    service_repo: ServiceRepo

    def execute(self, session: Session, deploy: Deploy | str, action: str, machine: Machine | str):
        session = self.get_user_action.run(session)
        try:
            self.check_permissions_uc.check_permission(session, USER_PERMISSION_SERVICE_ACTIONS)
        except CoreException:
            self.check_permissions_uc.check_permission(session, USER_PERMISSION_OPERATE_DEPLOYS)
        return self.service_api.execute_action_on_deploy(deploy, action, machine, actor=actor_name(session),
                                                         reason=f"Manual {action} from the control panel")
