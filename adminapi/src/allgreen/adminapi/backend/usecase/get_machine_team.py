from typing import Protocol

from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_pyauth_itskovichanton.entities import Session
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction

from src.allgreen.adminapi.backend.entity.common import USER_PERMISSION_READ_DEPLOYS
from src.allgreen.adminapi.backend.repo.machine import MachineRepo
from src.allgreen.adminapi.backend.usecase.check_account_permission import CheckAccountPermissionUseCase


class GetMachineTeamUseCase(Protocol):

    def get(self, session: Session, ip):
        ...


@bean
class GetMachineTeamUseCaseImpl(GetMachineTeamUseCase):
    check_permissions_uc: CheckAccountPermissionUseCase
    get_user_action: GetUserAction
    machine_repo: MachineRepo

    def get(self, session: Session, ip):
        session = self.get_user_action.run(session)
        self.check_permissions_uc.check_permission(session, USER_PERMISSION_READ_DEPLOYS)
        return self.machine_repo.get_team(ip) or []
