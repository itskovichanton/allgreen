from typing import Protocol

from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException
from src.mybootstrap_pyauth_itskovichanton.entities import Session
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction

from src.allgreen.adminapi.backend.apis.service_api import ServiceApi
from src.allgreen.adminapi.backend.entity.common import USER_PERMISSION_MACHINE_OPERATOR
from src.allgreen.adminapi.backend.repo.machine import MachineRepo
from src.allgreen.adminapi.backend.usecase.check_account_permission import CheckAccountPermissionUseCase


class MachineStatusUseCase(Protocol):

    def overview(self, session: Session, ip: str = None) -> list:
        ...

    def reboot(self, session: Session, ip: str):
        ...


def _text(row, key: str) -> str:
    if isinstance(row, dict):
        value = row.get(key)
    else:
        value = getattr(row, key, None)
    return "" if value is None else str(value)


def _flag(row, key: str) -> bool:
    value = row.get(key) if isinstance(row, dict) else getattr(row, key, None)
    return value is True or value == 1 or value == "t"


def _person(row) -> dict:
    return {
        "id": row.get("id") if isinstance(row, dict) else getattr(row, "id", None),
        "username": _text(row, "username"),
        "name": _text(row, "name"),
        "email": _text(row, "email"),
        "telegram_username": _text(row, "telegram_username"),
        "role": _text(row, "user_role"),
        "has_avatar": _flag(row, "has_avatar"),
    }


@bean
class MachineStatusUseCaseImpl(MachineStatusUseCase):
    check_permissions_uc: CheckAccountPermissionUseCase
    get_user_action: GetUserAction
    service_api: ServiceApi
    machine_repo: MachineRepo

    def overview(self, session: Session, ip: str = None) -> list:
        self.get_user_action.run(session)
        machines = self.service_api.machine_status(ip or None)
        if not isinstance(machines, list):
            return []
        for machine in machines:
            if not isinstance(machine, dict):
                continue
            team = self.machine_repo.get_team(machine.get("ip")) or []
            machine["team"] = [_person(row) for row in team]
        return machines

    def reboot(self, session: Session, ip: str):
        session = self.get_user_action.run(session)
        self.check_permissions_uc.check_permission(session, USER_PERMISSION_MACHINE_OPERATOR)
        if not ip:
            raise CoreException(message="Machine address is required")
        return self.service_api.reboot_machine(ip)
