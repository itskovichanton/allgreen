from typing import Protocol

from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException
from src.mybootstrap_pyauth_itskovichanton.entities import Session
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction

from src.allgreen.adminapi.backend.apis.service_api import ServiceApi
from src.allgreen.adminapi.backend.entity.common import USER_PERMISSION_MACHINE_OPERATOR
from src.allgreen.adminapi.backend.repo.machine import MachineRepo
from src.allgreen.adminapi.backend.usecase.check_account_permission import CheckAccountPermissionUseCase
from src.allgreen.adminapi.backend.usecase.machine_duty import MachineDutyUseCase, actor_name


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
        "can_take_duty": _flag(row, "can_take_duty"),
        "on_duty": False,
        "duty_role": "",
    }


@bean
class MachineStatusUseCaseImpl(MachineStatusUseCase):
    check_permissions_uc: CheckAccountPermissionUseCase
    get_user_action: GetUserAction
    service_api: ServiceApi
    machine_repo: MachineRepo
    machine_duty_uc: MachineDutyUseCase

    def overview(self, session: Session, ip: str = None) -> list:
        self.get_user_action.run(session)
        machines = self.service_api.machine_status(ip or None)
        if not isinstance(machines, list):
            return []
        ips = [machine.get("ip") for machine in machines if isinstance(machine, dict)]
        duty = self.machine_duty_uc.roles(ips)
        info = self.machine_duty_uc.details(ips)
        focused = (ip or "").strip()
        history = self.machine_duty_uc.recent(focused) if focused else None
        for machine in machines:
            if not isinstance(machine, dict):
                continue
            team = self.machine_repo.get_team(machine.get("ip")) or []
            officers = duty.get(machine.get("ip")) or {}
            people = [_person(row) for row in team]
            for person in people:
                role = officers.get(person.get("id")) or ""
                person["on_duty"] = bool(role)
                person["duty_role"] = role
            machine["team"] = people
            machine["duty"] = info.get(machine.get("ip"))
            if history is not None and machine.get("ip") == focused:
                machine["duty_log"] = history
        return machines

    def reboot(self, session: Session, ip: str):
        session = self.get_user_action.run(session)
        self.check_permissions_uc.check_permission(session, USER_PERMISSION_MACHINE_OPERATOR)
        if not ip:
            raise CoreException(message="Machine address is required")
        result = self.service_api.reboot_machine(ip)
        self.machine_duty_uc.tell(
            ip,
            f"{self.machine_duty_uc.label(ip)} is rebooting.\nBy: {actor_name(session)}.",
        )
        return result
