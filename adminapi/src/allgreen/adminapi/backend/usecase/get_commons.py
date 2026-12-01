from typing import Protocol

from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_pyauth_itskovichanton.entities import Session
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction

from src.allgreen.adminapi.backend.entity.common import Commons
from src.allgreen.adminapi.backend.repo.category import CategoryRepo
from src.allgreen.adminapi.backend.repo.service_group import ServiceGroupRepo
from src.allgreen.adminapi.backend.repo.user_permission import UserPermissionRepo


class GetCommonsUseCase(Protocol):

    def get(self, session: Session) -> Commons:
        ...


@bean
class GetCommonsUseCaseImpl(GetCommonsUseCase):
    get_user_action: GetUserAction
    service_group_repo: ServiceGroupRepo
    category_repo: CategoryRepo
    user_permission_repo: UserPermissionRepo

    def get(self, session: Session) -> Commons:
        session = self.get_user_action.run(session)
        return Commons(
            service_groups=self.service_group_repo.all(),
            categories=self.category_repo.all(),
            user_permissions=self.user_permission_repo.all(),
        )
