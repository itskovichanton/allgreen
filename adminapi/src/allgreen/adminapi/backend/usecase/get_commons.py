from typing import Protocol

from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_pyauth_itskovichanton.entities import Session
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction

from src.allgreen.adminapi.backend.entity.common import Commons
from src.allgreen.adminapi.backend.repo.country import CountryRepo
from src.allgreen.adminapi.backend.repo.service_category import ServiceCategoryRepo
from src.allgreen.adminapi.backend.repo.user_permission import UserPermissionRepo


class GetCommonsUseCase(Protocol):

    def get(self, session: Session) -> Commons:
        ...


@bean
class GetCommonsUseCaseImpl(GetCommonsUseCase):
    get_user_action: GetUserAction
    service_category_repo: ServiceCategoryRepo
    country_repo: CountryRepo
    user_permission_repo: UserPermissionRepo

    def get(self, session: Session) -> Commons:
        session = self.get_user_action.run(session)
        return Commons(
            service_categories=self.service_category_repo.all(),
            countries=self.country_repo.all(),
            user_permissions=self.user_permission_repo.all(),
        )
