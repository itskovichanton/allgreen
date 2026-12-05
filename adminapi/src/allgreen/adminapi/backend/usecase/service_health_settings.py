from typing import Protocol

from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_pyauth_itskovichanton.entities import Session
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction

from src.allgreen.adminapi.backend.apis.service_api import ServiceApi
from src.allgreen.adminapi.backend.entity.common import USER_PERMISSION_USER_CU
from src.allgreen.adminapi.backend.usecase.check_account_permission import CheckAccountPermissionUseCase


class ServiceHealthSettingsUseCase(Protocol):

    def get(self, session: Session) -> dict:
        ...

    def apply(self, session: Session, body: dict) -> dict:
        ...

    def get_service(self, session: Session, service: str) -> dict:
        ...

    def apply_service(self, session: Session, service: str, body: dict) -> dict:
        ...

    def set_enabled(self, session: Session, service: str, enabled: bool) -> dict:
        ...


@bean
class ServiceHealthSettingsUseCaseImpl(ServiceHealthSettingsUseCase):
    check_permissions_uc: CheckAccountPermissionUseCase
    get_user_action: GetUserAction
    service_api: ServiceApi

    def get(self, session: Session) -> dict:
        session = self.get_user_action.run(session)
        self.check_permissions_uc.check_permission(session, USER_PERMISSION_USER_CU)
        return self.service_api.health_settings()

    def apply(self, session: Session, body: dict) -> dict:
        session = self.get_user_action.run(session)
        self.check_permissions_uc.check_permission(session, USER_PERMISSION_USER_CU)
        return self.service_api.apply_health_settings(body or {})

    def get_service(self, session: Session, service: str) -> dict:
        session = self.get_user_action.run(session)
        self.check_permissions_uc.check_permission(session, USER_PERMISSION_USER_CU)
        return self.service_api.service_health_settings(service)

    def apply_service(self, session: Session, service: str, body: dict) -> dict:
        session = self.get_user_action.run(session)
        self.check_permissions_uc.check_permission(session, USER_PERMISSION_USER_CU)
        return self.service_api.apply_service_health_settings(service, body or {})

    def set_enabled(self, session: Session, service: str, enabled: bool) -> dict:
        session = self.get_user_action.run(session)
        self.check_permissions_uc.check_permission(session, USER_PERMISSION_USER_CU)
        return self.service_api.set_service_healthcheck(service, enabled)
