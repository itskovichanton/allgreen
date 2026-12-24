from typing import Protocol

from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_pyauth_itskovichanton.entities import Session
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction

from src.allgreen.adminapi.backend.entity.common import CATALOG_READ_PERMISSIONS, SearchServiceQuery, Service
from src.allgreen.adminapi.backend.repo.service import ServiceRepo
from src.allgreen.adminapi.backend.usecase.check_account_permission import CheckAccountPermissionUseCase
from src.allgreen.adminapi.backend.usecase.service_duty import ServiceDutyUseCase


class SearchServicesUseCase(Protocol):

    def search(self, session: Session, q: SearchServiceQuery = None) -> list[Service]:
        ...


@bean
class SearchServicesUseCaseImpl(SearchServicesUseCase):
    check_permissions_uc: CheckAccountPermissionUseCase
    get_user_action: GetUserAction
    service_repo: ServiceRepo
    service_duty_uc: ServiceDutyUseCase

    def search(self, session: Session, q: SearchServiceQuery = None) -> list[Service]:
        session = self.get_user_action.run(session)
        self.check_permissions_uc.check_any(session, *CATALOG_READ_PERMISSIONS)
        services = self.service_repo.search_services(q) or []
        self._attach_duty(services)
        for service in services:
            if isinstance(service.tags, str):
                service.tags = [part.strip() for part in service.tags.split(",") if part.strip()]
            elif isinstance(service.tags, list):
                service.tags = [part.strip() for part in service.tags if isinstance(part, str) and part.strip()]
        services.sort(key=lambda s: ((s.category.name if s.category else "") + (s.title or "")))
        return services

    def _attach_duty(self, services: list[Service]):
        duty = self.service_duty_uc.details([service.id for service in services if service.id])
        user_ids = []
        for service in services:
            for member in service.team or []:
                account = getattr(member, "account", None)
                user_id = getattr(account, "id", None)
                if isinstance(user_id, int):
                    user_ids.append(user_id)
        takers = self.service_duty_uc.taker_ids(user_ids)
        for service in services:
            info = duty.get(service.id)
            service.duty = info
            roles = {
                item.get("user_id"): item.get("role")
                for item in (info.get("officers") or [] if isinstance(info, dict) else [])
            }
            for member in service.team or []:
                account = getattr(member, "account", None)
                user_id = getattr(account, "id", None)
                role = roles.get(user_id) if isinstance(user_id, int) else None
                member.on_duty = bool(role)
                member.duty_role = role or ""
                member.can_take_duty = isinstance(user_id, int) and user_id in takers
