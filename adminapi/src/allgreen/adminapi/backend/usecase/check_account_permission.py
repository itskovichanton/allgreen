from typing import Protocol

from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException, ERR_REASON_ACCESS_DENIED
from src.mybootstrap_pyauth_itskovichanton.entities import Session, User

from src.allgreen.adminapi.backend.repo.user import DBUserRepo
from src.allgreen.adminapi.backend.repo.user_permission import UserPermissionRepo


class CheckAccountPermissionUseCase(Protocol):

    def check_permission(self, account: int | Session | User, action, *arg):
        ...

    def check_any(self, account: int | Session | User, *names):
        ...


@bean
class CheckAccountPermissionUseCaseImpl(CheckAccountPermissionUseCase):
    user_permission_repo: UserPermissionRepo
    user_repo: DBUserRepo

    def _fail(self, action):
        raise CoreException(message=f"The user does not have permission to perform action {action}",
                            reason=ERR_REASON_ACCESS_DENIED)

    def check_permission(self, auth_arg: int | Session | User, action, *arg):
        if self._is_service_account(auth_arg):
            return
        names = (action, *arg)
        if not self.user_permission_repo.has_permission(self.get_account_id(auth_arg, action), *names):
            self._fail(action)

    def check_any(self, auth_arg: int | Session | User, *names):
        """Pass when the account holds at least one of the named permissions."""
        if not names:
            self._fail("permission")
        if self._is_service_account(auth_arg):
            return
        account_id = self.get_account_id(auth_arg, names[0])
        if any(self.user_permission_repo.has_permission(account_id, name) for name in names):
            return
        self._fail(names[0])

    def _is_service_account(self, auth_arg) -> bool:
        account = auth_arg.account if isinstance(auth_arg, Session) else auth_arg
        if not isinstance(account, User) or isinstance(account.id, int):
            return False
        return account.username in getattr(self.user_repo, "_service_users", {})

    def get_account_id(self, auth_arg, action):
        if not auth_arg:
            self._fail(action)
        if isinstance(auth_arg, Session):
            auth_arg = auth_arg.account
        if not auth_arg:
            self._fail(action)
        if isinstance(auth_arg, (User,)):
            auth_arg = auth_arg.id
        if not isinstance(auth_arg, int):
            self._fail(action)
        return auth_arg
