from typing import Protocol

from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_pyauth_itskovichanton.entities import Session
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction

from src.allgreen.adminapi.backend.entity.common import USER_PERMISSION_READ_SERVICE, UserProfile
from src.allgreen.adminapi.backend.repo.user import DBUserRepo
from src.allgreen.adminapi.backend.usecase.check_account_permission import CheckAccountPermissionUseCase


class GetUserUseCase(Protocol):

    def get(self, session: Session, user_id: int) -> UserProfile | None:
        ...


@bean
class GetUserUseCaseImpl(GetUserUseCase):
    check_permissions_uc: CheckAccountPermissionUseCase
    get_user_action: GetUserAction
    user_repo: DBUserRepo

    def get(self, session: Session, user_id: int) -> UserProfile | None:
        session = self.get_user_action.run(session)
        self.check_permissions_uc.check_permission(session, USER_PERMISSION_READ_SERVICE)
        return self.user_repo.find_public(int(user_id))
