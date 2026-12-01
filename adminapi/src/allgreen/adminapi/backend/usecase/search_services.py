from typing import Protocol

from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_pyauth_itskovichanton.entities import Session
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction

from src.allgreen.adminapi.backend.entity.common import SearchServiceQuery, Service, USER_PERMISSION_READ_SERVICE
from src.allgreen.adminapi.backend.repo.service import ServiceRepo
from src.allgreen.adminapi.backend.usecase.check_account_permission import CheckAccountPermissionUseCase


class SearchServicesUseCase(Protocol):

    def search(self, session: Session, q: SearchServiceQuery = None) -> list[Service]:
        ...


@bean
class SearchServicesUseCaseImpl(SearchServicesUseCase):
    check_permissions_uc: CheckAccountPermissionUseCase
    get_user_action: GetUserAction
    service_repo: ServiceRepo

    def search(self, session: Session, q: SearchServiceQuery = None) -> list[Service]:
        session = self.get_user_action.run(session)
        self.check_permissions_uc.check_permission(session, USER_PERMISSION_READ_SERVICE)
        services = self.service_repo.search_services(q) or []
        for service in services:
            if isinstance(service.tags, str):
                service.tags = [part.strip() for part in service.tags.split(",") if part.strip()]
            elif isinstance(service.tags, list):
                service.tags = [part.strip() for part in service.tags if isinstance(part, str) and part.strip()]
        services.sort(key=lambda s: ((s.category.name if s.category else "") + (s.title or "")))
        return services
