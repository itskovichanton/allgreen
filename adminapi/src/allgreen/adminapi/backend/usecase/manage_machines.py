from typing import Protocol

from peewee import IntegrityError
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException
from src.mybootstrap_pyauth_itskovichanton.entities import Session
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction

from src.allgreen.adminapi.backend.entity.common import (
    USER_PERMISSION_USER_CU,
    USER_PERMISSION_USER_DELETE,
    USER_PERMISSION_USER_READ,
)
from src.allgreen.adminapi.backend.repo.machine_catalog import MachineCatalogM, service_database
from src.allgreen.adminapi.backend.repo.schema import UserMachineRolesM
from src.allgreen.adminapi.backend.repo.user import DBUserRepo
from src.allgreen.adminapi.backend.usecase.check_account_permission import CheckAccountPermissionUseCase
from src.allgreen.adminapi.backend.usecase.machine_duty import MachineDutyUseCase, actor_name


class ManageMachinesUseCase(Protocol):

    def list_machines(self, session: Session) -> list:
        ...

    def save_machine(self, session: Session, body: dict) -> dict:
        ...

    def delete_machine(self, session: Session, ip: str) -> dict:
        ...


def _clean(value) -> str:
    return str(value or "").strip()


def _card(row: MachineCatalogM) -> dict:
    password = row.agent_password or ""
    return {
        "ip": row.ip,
        "name": row.name or "",
        "description": row.description or "",
        "env": row.env or "",
        "category": row.category or "",
        "agent_port": row.agent_port if row.agent_port is not None else 4001,
        "agent_username": row.agent_username or "",
        "agent_password_set": bool(password),
        "healthcheck_enabled": row.healthcheck_enabled is not False,
    }


def _port(value) -> int:
    text = _clean(value) or "4001"
    try:
        port = int(text)
    except ValueError:
        raise CoreException(message="Agent port must be a number")
    if port < 1 or port > 65535:
        raise CoreException(message="Agent port must be from 1 to 65535")
    return port


def _agent_username(value) -> str | None:
    text = _clean(value)
    return text or None


def _healthcheck_enabled(body: dict, current: MachineCatalogM | None) -> bool:
    if "healthcheck_enabled" not in body or body.get("healthcheck_enabled") is None:
        if current is not None and current.healthcheck_enabled is not None:
            return bool(current.healthcheck_enabled)
        return True
    return bool(body.get("healthcheck_enabled"))


def _agent_password(body: dict, current: MachineCatalogM | None) -> str | None:
    # Blank keeps the stored password. clear_agent_password resets to the global default.
    if body.get("clear_agent_password") is True:
        return None
    if "agent_password" not in body:
        return current.agent_password if current else None
    text = body.get("agent_password")
    if text is None:
        return current.agent_password if current else None
    text = str(text)
    if text == "":
        return current.agent_password if current else None
    return text


@bean
class ManageMachinesUseCaseImpl(ManageMachinesUseCase):
    check_permissions_uc: CheckAccountPermissionUseCase
    get_user_action: GetUserAction
    user_repo: DBUserRepo
    machine_duty_uc: MachineDutyUseCase

    def list_machines(self, session: Session) -> list:
        self._require(session, USER_PERMISSION_USER_READ, USER_PERMISSION_USER_CU)
        rows = MachineCatalogM.select().order_by(MachineCatalogM.ip)
        return [_card(row) for row in rows]

    def save_machine(self, session: Session, body: dict) -> dict:
        self._require(session, USER_PERMISSION_USER_CU)
        ip = _clean(body.get("ip"))
        if not ip:
            raise CoreException(message="ip is required")
        original = _clean(body.get("original_ip")) or ip
        previous_checks = None
        try:
            with service_database.atomic():
                current = MachineCatalogM.get_or_none(MachineCatalogM.ip == original)
                if current is not None:
                    previous_checks = current.healthcheck_enabled is not False
                data = {
                    "ip": ip,
                    "name": _clean(body.get("name")) or None,
                    "description": _clean(body.get("description")) or None,
                    "env": _clean(body.get("env")) or None,
                    "category": _clean(body.get("category")) or None,
                    "agent_port": _port(body.get("agent_port")),
                    "agent_username": _agent_username(body.get("agent_username")),
                    "agent_password": _agent_password(body, current),
                    "healthcheck_enabled": _healthcheck_enabled(body, current),
                }
                if current is None:
                    if MachineCatalogM.get_or_none(MachineCatalogM.ip == ip):
                        raise CoreException(message="A machine with this IP already exists")
                    current = MachineCatalogM.create(**data)
                elif ip != original:
                    if MachineCatalogM.get_or_none(MachineCatalogM.ip == ip):
                        raise CoreException(message="A machine with this IP already exists")
                    current.delete_instance()
                    current = MachineCatalogM.create(**data)
                else:
                    for key, value in data.items():
                        setattr(current, key, value)
                    current.save()
        except IntegrityError:
            raise CoreException(message="A machine with this IP already exists")
        if ip != original:
            UserMachineRolesM.update(ip=ip).where(UserMachineRolesM.ip == original).execute()
            self.machine_duty_uc.rename_machine(original, ip)
        if previous_checks is not None and previous_checks != bool(data["healthcheck_enabled"]):
            state = "resumed" if data["healthcheck_enabled"] else "stopped"
            self.machine_duty_uc.tell(
                ip,
                f"Health checks on {self.machine_duty_uc.label(ip)} were {state}.\nBy: {actor_name(session)}.",
            )
        return _card(current)

    def delete_machine(self, session: Session, ip: str) -> dict:
        self._require(session, USER_PERMISSION_USER_DELETE)
        ip = _clean(ip)
        if not ip:
            raise CoreException(message="ip is required")
        deleted = MachineCatalogM.delete().where(MachineCatalogM.ip == ip).execute()
        if not deleted:
            raise CoreException(message="Machine was not found")
        self.machine_duty_uc.clear_machine(ip)
        return {"deleted": True}

    def _require(self, session: Session, *permissions: str):
        session = self.get_user_action.run(session)
        account = session.account
        if account and account.username in getattr(self.user_repo, "_service_users", {}):
            return session
        for permission in permissions:
            try:
                self.check_permissions_uc.check_permission(session, permission)
                return session
            except CoreException:
                continue
        self.check_permissions_uc.check_permission(session, permissions[0])
        return session
