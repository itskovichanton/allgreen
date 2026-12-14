import secrets
from datetime import datetime, timedelta, timezone
from typing import Protocol
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from peewee import IntegrityError, fn
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException
from src.mybootstrap_pyauth_itskovichanton.entities import Session
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction

from src.allgreen.adminapi.backend.apis.object_storage import ObjectStorage
from src.allgreen.adminapi.backend.entity.common import (
    LEGACY_ACTION_PERMISSIONS,
    LEGACY_APP_PERMISSIONS,
    MANAGED_USER_PERMISSIONS,
    USER_PERMISSION_AVATAR_SET_OTHERS,
    USER_PERMISSION_SERVICE_ACTIONS,
    USER_PERMISSION_EDIT_SERVICE_TEAMS,
    USER_PERMISSION_TAKE_MACHINE_DUTY,
    USER_PERMISSION_TAKE_SERVICE_DUTY,
    USER_PERMISSION_USER_CU,
    USER_PERMISSION_USER_DELETE,
    USER_PERMISSION_USER_READ,
)
from src.allgreen.adminapi.backend.repo.schema import (
    DictUserPermissionM,
    QuickAccessM,
    ServiceM,
    UserM,
    UserMachineRolesM,
    UserPermissionM,
    UserServiceRolesM,
)
from src.allgreen.adminapi.backend.repo.user import DBUserRepo
from src.allgreen.adminapi.backend.usecase.check_account_permission import CheckAccountPermissionUseCase
from src.allgreen.adminapi.backend.usecase.machine_duty import MachineDutyUseCase
from src.allgreen.adminapi.backend.usecase.service_duty import ServiceDutyUseCase


class ManageUsersUseCase(Protocol):

    def me(self, session: Session) -> dict:
        ...

    def catalog(self, session: Session) -> dict:
        ...

    def list_users(self, session: Session) -> list:
        ...

    def create_user(self, session: Session, body: dict) -> dict:
        ...

    def update_user(self, session: Session, body: dict) -> dict:
        ...

    def delete_user(self, session: Session, user_id: int) -> dict:
        ...

    def set_avatar(self, session: Session, user_id: int, data: bytes) -> dict:
        ...

    def clear_avatar(self, session: Session, user_id: int) -> dict:
        ...

    def read_avatar(self, session: Session, user_id: int) -> tuple[bytes, str]:
        ...

    def telegram_verify(self, session: Session, telegram_username: str, chat_id: int) -> dict:
        ...

    def telegram_reset_pin(self, session: Session, telegram_username: str) -> dict:
        ...

    def telegram_daily_pins(self, session: Session) -> list:
        ...

    def update_my_timezone(self, session: Session, body: dict) -> dict:
        ...


def _clean(value) -> str:
    return str(value or "").strip()


def _telegram_name(value) -> str:
    return _clean(value).lstrip("@").lower()


def _normalize_timezone(value) -> str | None:
    """IANA name, or None when the client should follow the browser."""
    raw = _clean(value)
    if not raw or raw.lower() in ("auto", "browser", "local"):
        return None
    try:
        ZoneInfo(raw)
    except (ZoneInfoNotFoundError, ValueError, TypeError) as ex:
        raise CoreException(message="Unknown timezone") from ex
    return raw


_AVATAR_LIMIT = 2 * 1024 * 1024


def _image_type(data: bytes) -> str:
    if not data:
        raise CoreException(message="The file is empty")
    if len(data) > _AVATAR_LIMIT:
        raise CoreException(message="The image must be 2 MB or smaller")
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(data) >= 12 and data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp"
    raise CoreException(message="Use a JPEG, PNG, or WebP image")


def _pin() -> str:
    return f"{secrets.randbelow(900000) + 100000}"


def _require_text(body: dict, key: str) -> str:
    value = _clean(body.get(key))
    if not value:
        raise CoreException(message=f"{key} is required")
    return value


@bean
class ManageUsersUseCaseImpl(ManageUsersUseCase):
    check_permissions_uc: CheckAccountPermissionUseCase
    get_user_action: GetUserAction
    user_repo: DBUserRepo
    storage: ObjectStorage
    machine_duty_uc: MachineDutyUseCase
    service_duty_uc: ServiceDutyUseCase

    def me(self, session: Session) -> dict:
        session = self.get_user_action.run(session)
        account = session.account
        row = UserM.select(UserM.avatar_key, UserM.timezone).where(UserM.id == account.id).first()
        return {
            "id": account.id,
            "username": account.username,
            "name": account.name,
            "role": account.role,
            "permissions": self._permission_names(account.id),
            "has_avatar": bool(row and row.avatar_key),
            "timezone": (row.timezone if row and row.timezone else None),
        }

    def update_my_timezone(self, session: Session, body: dict) -> dict:
        session = self.get_user_action.run(session)
        account = session.account
        if not account or not isinstance(account.id, int):
            raise CoreException(message="Access denied")
        row = self._live_user(account.id)
        row.timezone = _normalize_timezone(body.get("timezone") if isinstance(body, dict) else None)
        row.save()
        return {
            "id": row.id,
            "timezone": row.timezone,
        }

    def catalog(self, session: Session) -> dict:
        self._require(session, USER_PERMISSION_USER_READ, USER_PERMISSION_USER_CU)
        services = [
            {"id": row.id, "name": row.name, "title": row.title}
            for row in ServiceM.select(ServiceM.id, ServiceM.name, ServiceM.title).order_by(ServiceM.title)
        ]
        return {"services": services, "permissions": list(MANAGED_USER_PERMISSIONS)}

    def list_users(self, session: Session) -> list:
        self._require(session, USER_PERMISSION_USER_READ, USER_PERMISSION_USER_CU, USER_PERMISSION_EDIT_SERVICE_TEAMS)
        rows = (UserM.select()
                .where(UserM.deleted_at.is_null())
                .order_by(UserM.username))
        return [self._card(row) for row in rows]

    def create_user(self, session: Session, body: dict) -> dict:
        self._require(session, USER_PERMISSION_USER_CU, USER_PERMISSION_EDIT_SERVICE_TEAMS)
        username = _require_text(body, "username")
        name = _clean(body.get("name")) or username
        email = _require_text(body, "email")
        telegram = _telegram_name(_require_text(body, "telegram_username"))
        try:
            row = UserM.create(
                username=username,
                name=name,
                email=email,
                telegram_username=telegram,
                role=_clean(body.get("role")) or "user",
                status=1,
                timezone=_normalize_timezone(body.get("timezone")),
            )
        except IntegrityError as ex:
            raise CoreException(message="A user with this username, email, or Telegram name already exists") from ex
        self._save_access(row.id, body)
        return self._card(UserM.get_by_id(row.id))

    def update_user(self, session: Session, body: dict) -> dict:
        self._require(session, USER_PERMISSION_USER_CU, USER_PERMISSION_EDIT_SERVICE_TEAMS)
        row = self._live_user(body.get("id"))
        email = _require_text(body, "email")
        telegram = _telegram_name(_require_text(body, "telegram_username"))
        row.name = _clean(body.get("name")) or row.username
        row.email = email
        row.telegram_username = telegram
        if _clean(body.get("role")):
            row.role = _clean(body.get("role"))
        if "timezone" in body:
            row.timezone = _normalize_timezone(body.get("timezone"))
        try:
            row.save()
        except IntegrityError as ex:
            raise CoreException(message="A user with this email or Telegram name already exists") from ex
        self._save_access(row.id, body)
        return self._card(UserM.get_by_id(row.id))

    def delete_user(self, session: Session, user_id: int) -> dict:
        self._require(session, USER_PERMISSION_USER_DELETE, USER_PERMISSION_EDIT_SERVICE_TEAMS)
        row = self._live_user(user_id)
        if row.username == "admin":
            raise CoreException(message="The admin account cannot be deleted")
        self.machine_duty_uc.release_user(row.id, "Your account was removed.")
        self.service_duty_uc.release_user(row.id, "Your account was removed.")
        row.deleted_at = datetime.now(timezone.utc).replace(tzinfo=None)
        row.save()
        return {"id": row.id}

    def set_avatar(self, session: Session, user_id: int, data: bytes) -> dict:
        row = self._avatar_target(session, user_id)
        content_type = _image_type(data)
        key = f"avatars/{row.id}"
        self.storage.put(key, data, content_type)
        row.avatar_key = key
        row.save()
        return self._card(UserM.get_by_id(row.id))

    def clear_avatar(self, session: Session, user_id: int) -> dict:
        row = self._avatar_target(session, user_id)
        if row.avatar_key:
            self.storage.delete(row.avatar_key)
            row.avatar_key = None
            row.save()
        return self._card(UserM.get_by_id(row.id))

    def read_avatar(self, session: Session, user_id: int) -> tuple[bytes, str]:
        self.get_user_action.run(session)
        row = self._live_user(user_id)
        if not row.avatar_key:
            raise CoreException(message="This user has no avatar")
        return self.storage.get(row.avatar_key)

    def telegram_verify(self, session: Session, telegram_username: str, chat_id: int) -> dict:
        self._service_only(session)
        row = self._by_telegram(telegram_username)
        if row is None:
            return {"ok": False}
        if chat_id is None:
            raise CoreException(message="chat_id is required")
        UserM.update(telegram_chat_id=int(chat_id)).where(UserM.id == row.id).execute()
        existing = QuickAccessM.select().where(QuickAccessM.user == row.id).first()
        if existing:
            return {"ok": True, "already": True, "username": row.username}
        pin = _pin()
        QuickAccessM.insert(pin=pin, updated_at=datetime.now(), user=row.id).execute()
        return {"ok": True, "already": False, "username": row.username, "pin": pin}

    def telegram_reset_pin(self, session: Session, telegram_username: str) -> dict:
        self._service_only(session)
        row = self._by_telegram(telegram_username)
        if row is None or not row.telegram_chat_id:
            return {"ok": False}
        pin = self._replace_pin(row.id)
        return {"ok": True, "username": row.username, "pin": pin, "chat_id": row.telegram_chat_id}

    def telegram_daily_pins(self, session: Session) -> list:
        self._service_only(session)
        cutoff = datetime.now() - timedelta(hours=20)
        issued = []
        rows = (UserM.select()
                .where(UserM.deleted_at.is_null() & UserM.telegram_chat_id.is_null(False)))
        for row in rows:
            current = QuickAccessM.select().where(QuickAccessM.user == row.id).first()
            if current and current.updated_at and current.updated_at >= cutoff:
                continue
            pin = self._replace_pin(row.id)
            issued.append({"chat_id": row.telegram_chat_id, "username": row.username, "pin": pin})
        return issued

    def _service_only(self, session: Session):
        session = self.get_user_action.run(session)
        account = session.account
        if not account or account.username not in getattr(self.user_repo, "_service_users", {}):
            raise CoreException(message="Access denied")
        return session

    def _require(self, session: Session, *names: str) -> Session:
        session = self.get_user_action.run(session)
        account = session.account
        if account and account.username in getattr(self.user_repo, "_service_users", {}):
            return session
        for name in names:
            try:
                self.check_permissions_uc.check_permission(session, name)
                return session
            except CoreException:
                continue
        self.check_permissions_uc.check_permission(session, names[0])
        return session

    def _avatar_target(self, session: Session, user_id) -> UserM:
        session = self.get_user_action.run(session)
        account = session.account
        row = self._live_user(user_id)
        if account and (account.id == row.id or account.username in getattr(self.user_repo, "_service_users", {})):
            return row
        self.check_permissions_uc.check_permission(session, USER_PERMISSION_AVATAR_SET_OTHERS)
        return row

    def _live_user(self, user_id) -> UserM:
        try:
            user_id = int(user_id)
        except (TypeError, ValueError):
            raise CoreException(message="User id is required")
        row = UserM.select().where((UserM.id == user_id) & UserM.deleted_at.is_null()).first()
        if row is None:
            raise CoreException(message="User does not exist")
        return row

    def _by_telegram(self, telegram_username: str):
        name = _telegram_name(telegram_username)
        if not name:
            return None
        return (UserM.select()
                .where((fn.LOWER(UserM.telegram_username) == name) & UserM.deleted_at.is_null())
                .first())

    def _replace_pin(self, user_id: int) -> str:
        pin = _pin()
        QuickAccessM.delete().where(QuickAccessM.user == user_id).execute()
        QuickAccessM.insert(pin=pin, updated_at=datetime.now(), user=user_id).execute()
        return pin

    def _save_access(self, user_id: int, body: dict):
        wanted = [name for name in (body.get("permissions") or []) if name in MANAGED_USER_PERMISSIONS]
        managed_ids = [row.id for row in DictUserPermissionM.select().where(DictUserPermissionM.name << MANAGED_USER_PERMISSIONS)]
        if managed_ids:
            UserPermissionM.delete().where(
                (UserPermissionM.user_id == user_id) & (UserPermissionM.permission_id << managed_ids)
            ).execute()
        if wanted:
            ids = [row.id for row in DictUserPermissionM.select().where(DictUserPermissionM.name << wanted)]
            UserPermissionM.insert_many([
                {"user_id": user_id, "permission_id": permission_id} for permission_id in ids
            ]).execute()

        implied = list(LEGACY_APP_PERMISSIONS) if wanted else []
        if USER_PERMISSION_SERVICE_ACTIONS in wanted:
            implied.extend(LEGACY_ACTION_PERMISSIONS)
        legacy_ids = [
            row.id for row in DictUserPermissionM.select().where(
                DictUserPermissionM.name << (LEGACY_APP_PERMISSIONS + LEGACY_ACTION_PERMISSIONS)
            )
        ]
        if legacy_ids:
            UserPermissionM.delete().where(
                (UserPermissionM.user_id == user_id) & (UserPermissionM.permission_id << legacy_ids)
            ).execute()
        if implied:
            implied_ids = [row.id for row in DictUserPermissionM.select().where(DictUserPermissionM.name << implied)]
            if implied_ids:
                UserPermissionM.insert_many([
                    {"user_id": user_id, "permission_id": permission_id} for permission_id in implied_ids
                ]).execute()

        UserServiceRolesM.delete().where(UserServiceRolesM.user_id == user_id).execute()
        service_rows = []
        for item in body.get("service_roles") or []:
            role = _clean(item.get("user_role") if isinstance(item, dict) else "")
            service_id = item.get("service_id") if isinstance(item, dict) else None
            if role and service_id:
                service_rows.append({"user_id": user_id, "service_id": int(service_id), "user_role": role})
        if service_rows:
            UserServiceRolesM.insert_many(service_rows).execute()

        UserMachineRolesM.delete().where(UserMachineRolesM.user_id == user_id).execute()
        machine_rows = []
        for item in body.get("machine_roles") or []:
            role = _clean(item.get("user_role") if isinstance(item, dict) else "")
            ip = _clean(item.get("ip") if isinstance(item, dict) else "")
            if role and ip:
                machine_rows.append({"user_id": user_id, "ip": ip, "user_role": role})
        if machine_rows:
            UserMachineRolesM.insert_many(machine_rows).execute()
        self.machine_duty_uc.keep_user_machines(user_id, [item["ip"] for item in machine_rows])
        self.service_duty_uc.keep_user_services(user_id, [item["service_id"] for item in service_rows])
        if USER_PERMISSION_TAKE_MACHINE_DUTY not in wanted:
            self.machine_duty_uc.release_user(
                user_id, "You no longer have permission to take machine duty.",
            )
        if USER_PERMISSION_TAKE_SERVICE_DUTY not in wanted:
            self.service_duty_uc.release_user(
                user_id, "You no longer have permission to take service duty.",
            )

    def _permission_names(self, user_id) -> list:
        if not isinstance(user_id, int):
            return list(MANAGED_USER_PERMISSIONS)
        rows = (DictUserPermissionM.select(DictUserPermissionM.name)
                .join(UserPermissionM, on=(UserPermissionM.permission_id == DictUserPermissionM.id))
                .where(UserPermissionM.user_id == user_id))
        return [row.name for row in rows]

    def _card(self, row: UserM) -> dict:
        service_roles = [
            {"service_id": item.service_id, "user_role": item.user_role}
            for item in UserServiceRolesM.select().where(UserServiceRolesM.user_id == row.id)
        ]
        machine_roles = [
            {"ip": item.ip, "user_role": item.user_role}
            for item in UserMachineRolesM.select().where(UserMachineRolesM.user_id == row.id)
        ]
        return {
            "id": row.id,
            "username": row.username,
            "name": row.name,
            "email": row.email,
            "role": row.role,
            "telegram_username": row.telegram_username,
            "timezone": row.timezone or None,
            "verified": bool(row.telegram_chat_id),
            "permissions": self._permission_names(row.id),
            "has_avatar": bool(row.avatar_key),
            "service_roles": service_roles,
            "machine_roles": machine_roles,
        }
