from typing import Protocol

from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_pyauth_itskovichanton.entities import Session
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction

from src.allgreen.adminapi.backend.apis.service_api import ServiceApi
from src.allgreen.adminapi.backend.entity.common import USER_PERMISSION_USER_CU
from src.allgreen.adminapi.backend.usecase.check_account_permission import CheckAccountPermissionUseCase
from src.allgreen.adminapi.backend.usecase.machine_duty import MachineDutyUseCase, actor_name


def _machine_ips(raw) -> list[str]:
    if not isinstance(raw, list):
        return []
    ips = []
    for item in raw:
        text = str(item or "").strip()
        if text and text not in ips:
            ips.append(text)
    return ips[:20]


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
    machine_duty_uc: MachineDutyUseCase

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
        body = dict(body or {})
        ips = _machine_ips(body.pop("machine_ips", None))
        reset = body.get("reset") is True
        result = self.service_api.apply_service_health_settings(service, body)
        verb = "reset to the defaults" if reset else "changed"
        text = f"Health limits for {service} were {verb}.\nBy: {actor_name(session)}."
        for ip in ips:
            self.machine_duty_uc.tell(ip, text)
        return result

    def set_enabled(self, session: Session, service: str, enabled: bool, machine_ips=None) -> dict:
        session = self.get_user_action.run(session)
        self.check_permissions_uc.check_permission(session, USER_PERMISSION_USER_CU)
        result = self.service_api.set_service_healthcheck(service, enabled)
        state = "resumed" if enabled else "stopped"
        text = f"Health checks for {service} were {state}.\nBy: {actor_name(session)}."
        for ip in _machine_ips(machine_ips):
            self.machine_duty_uc.tell(ip, text)
        return result
