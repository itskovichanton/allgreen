import zlib
from datetime import datetime
from typing import Protocol

import requests
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException, ERR_REASON_ACCESS_DENIED
from src.mybootstrap_pyauth_itskovichanton.entities import Session
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction

from src.allgreen.adminapi.backend.entity.common import (
    USER_PERMISSION_ASSIGN_MACHINE_DUTY,
    USER_PERMISSION_TAKE_MACHINE_DUTY,
)
from src.allgreen.adminapi.backend.repo.machine_catalog import MachineCatalogM
from src.allgreen.adminapi.backend.repo.schema import MachineDutyLogM, MachineDutyM, UserM, UserMachineRolesM, database
from src.allgreen.adminapi.backend.repo.user import DBUserRepo
from src.allgreen.adminapi.backend.repo.user_permission import UserPermissionRepo
from src.allgreen.adminapi.backend.usecase.check_account_permission import CheckAccountPermissionUseCase


class MachineDutyUseCase(Protocol):

    def assign(self, session: Session, ip: str, user_id: int) -> dict:
        ...

    def clear(self, session: Session, ip: str) -> dict:
        ...

    def officer_ids(self, ips: list[str]) -> dict[str, int]:
        ...

    def details(self, ips: list[str]) -> dict[str, dict]:
        ...

    def recent(self, ip: str, limit: int = 8) -> list[dict]:
        ...

    def roster(self, session: Session) -> list[dict]:
        ...

    def coverage_for(self, user_id: int) -> list[dict]:
        ...

    def leave_owned(self, user_id: int, ip: str) -> dict:
        ...

    def tell(self, ip: str, text: str) -> bool:
        ...

    def tell_user(self, user_id: int, text: str, card: dict | None = None) -> bool:
        ...

    def tell_everyone(self, text: str) -> set[int]:
        ...

    def notify(self, session: Session, ip: str, subject: str, message: str) -> dict:
        ...

    def rename_machine(self, old_ip: str, new_ip: str):
        ...

    def clear_machine(self, ip: str):
        ...

    def clear_user(self, user_id: int):
        ...

    def release_user(self, user_id: int, reason: str):
        ...

    def keep_user_machines(self, user_id: int, ips: list[str]):
        ...

    def label(self, ip: str) -> str:
        ...


def actor_name(session: Session | None) -> str:
    account = getattr(session, "account", None)
    if account is None:
        return "someone"
    name = str(getattr(account, "name", None) or "").strip()
    username = str(getattr(account, "username", None) or "").strip()
    if name and username and name != username:
        return f"{name} ({username})"
    return name or username or "someone"


def _clean(value) -> str:
    return str(value or "").strip()


def _person_label(row: UserM | None) -> str:
    if row is None:
        return ""
    name = _clean(row.name) or _clean(row.username) or "someone"
    telegram = _clean(row.telegram_username).lstrip("@")
    if telegram:
        return f"{name} (@{telegram})"
    return name


def _stamp(value) -> str | None:
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M")
    return None


def _event_text(subject: str, message: str) -> str:
    subject = _clean(subject)
    message = _clean(message)
    if len(message) > 2500:
        message = message[:2500] + "…"
    if subject and message:
        return f"{subject}\n\n{message}"
    return subject or message


@bean(alerts_url=("alerts.url", str, "http://127.0.0.1:8084"))
class MachineDutyUseCaseImpl(MachineDutyUseCase):
    check_permissions_uc: CheckAccountPermissionUseCase
    get_user_action: GetUserAction
    user_repo: DBUserRepo
    user_permission_repo: UserPermissionRepo
    logger_service: LoggerService

    def init(self, **kwargs):
        self._logger = self.logger_service.get_file_logger("machine-duty")
        self._http = requests.Session()
        self._http.timeout = 20

    def assign(self, session: Session, ip: str, user_id: int) -> dict:
        session = self.get_user_action.run(session)
        ip = _clean(ip)
        if not ip:
            raise CoreException(message="Machine address is required")
        try:
            user_id = int(user_id)
        except (TypeError, ValueError):
            raise CoreException(message="Choose a person on this machine")
        target = UserM.select().where((UserM.id == user_id) & UserM.deleted_at.is_null()).first()
        if target is None:
            raise CoreException(message="User does not exist")
        on_team = UserMachineRolesM.select().where(
            (UserMachineRolesM.user_id == user_id) & (UserMachineRolesM.ip == ip)
        ).first()
        if on_team is None:
            raise CoreException(message="This person is not on the machine team")
        if not self.user_permission_repo.has_permission(user_id, USER_PERMISSION_TAKE_MACHINE_DUTY):
            raise CoreException(message="This person cannot take machine duty")

        account = session.account
        caller_id = account.id if account is not None and isinstance(account.id, int) else None
        if caller_id == user_id:
            self.check_permissions_uc.check_any(
                session, USER_PERMISSION_TAKE_MACHINE_DUTY, USER_PERMISSION_ASSIGN_MACHINE_DUTY,
            )
        else:
            self.check_permissions_uc.check_permission(session, USER_PERMISSION_ASSIGN_MACHINE_DUTY)

        with database.atomic():
            database.execute_sql(
                "SELECT pg_advisory_xact_lock(%s)",
                (zlib.crc32(f"duty:{ip}".encode()) % (2 ** 31),),
            )
            current = MachineDutyM.get_or_none(MachineDutyM.ip == ip)
            if current is not None and current.user_id == user_id:
                return {
                    "ip": ip,
                    "user_id": user_id,
                    "previous": None,
                    "notified": False,
                    "already": True,
                }
            previous = None
            if current is not None:
                previous_user = UserM.get_or_none(UserM.id == current.user_id)
                previous = {
                    "id": current.user_id,
                    "name": _clean(previous_user.name) if previous_user else "",
                    "username": _clean(previous_user.username) if previous_user else "",
                }
                previous_label = _person_label(previous_user)
            else:
                previous_label = ""
                previous_user = None
            MachineDutyM.delete().where(MachineDutyM.ip == ip).execute()
            MachineDutyM.create(
                ip=ip,
                user_id=user_id,
                assigned_by=caller_id,
                assigned_at=datetime.now(),
            )

        took_it = caller_id == user_id
        label = self.label(ip)
        lines = [f"You are now on duty for {label}."]
        if previous_label:
            lines.append(f"Previous duty: {previous_label}.")
        else:
            lines.append("Nobody was on duty before you.")
        if took_it:
            lines.append("You took this duty.")
        else:
            lines.append(f"Assigned by: {actor_name(session)}.")
        notified = self.tell(ip, "\n".join(lines))
        if previous and previous.get("id") not in (None, user_id):
            who = _person_label(target)
            if took_it:
                handoff = f"{who} took duty on {label}."
            else:
                handoff = f"{who} is now on duty for {label}.\nAssigned by: {actor_name(session)}."
            self.tell_user(previous["id"], f"You are no longer on duty for {label}.\n{handoff}")
        if took_it:
            self._log(ip, user_id, caller_id, f"{_person_label(target)} took duty.")
        else:
            self._log(ip, user_id, caller_id, f"{_person_label(target)} was assigned by {actor_name(session)}.")
        return {
            "ip": ip,
            "user_id": user_id,
            "previous": previous,
            "notified": notified,
            "already": False,
        }

    def clear(self, session: Session, ip: str) -> dict:
        session = self.get_user_action.run(session)
        ip = _clean(ip)
        if not ip:
            raise CoreException(message="Machine address is required")
        row = MachineDutyM.get_or_none(MachineDutyM.ip == ip)
        if row is None:
            return {"cleared": False, "notified": False}
        account = session.account
        caller_id = account.id if account is not None and isinstance(account.id, int) else None
        if caller_id != row.user_id:
            self.check_permissions_uc.check_permission(session, USER_PERMISSION_ASSIGN_MACHINE_DUTY)
        user = UserM.get_or_none(UserM.id == row.user_id)
        label = self.label(ip)
        if caller_id == row.user_id:
            text = f"You are no longer on duty for {label}.\nYou left this duty."
            note = f"{_person_label(user)} left duty."
        else:
            text = f"You are no longer on duty for {label}.\nCleared by: {actor_name(session)}."
            note = f"{_person_label(user)} was taken off duty by {actor_name(session)}."
        notified = self.tell_user(row.user_id, text)
        MachineDutyM.delete().where(MachineDutyM.ip == ip).execute()
        self._log(ip, row.user_id, caller_id, note)
        return {"cleared": True, "notified": notified}

    def officer_ids(self, ips: list[str]) -> dict[str, int]:
        cleaned = [ip for ip in (_clean(item) for item in ips) if ip]
        if not cleaned:
            return {}
        rows = MachineDutyM.select().where(MachineDutyM.ip << cleaned)
        return {row.ip: row.user_id for row in rows}

    def details(self, ips: list[str]) -> dict[str, dict]:
        cleaned = [ip for ip in (_clean(item) for item in ips) if ip]
        if not cleaned:
            return {}
        rows = list(MachineDutyM.select().where(MachineDutyM.ip << cleaned))
        user_ids = {row.user_id for row in rows}
        user_ids.update(row.assigned_by for row in rows if row.assigned_by)
        names = self._names(user_ids)
        return {
            row.ip: {
                "user_id": row.user_id,
                "since": _stamp(row.assigned_at),
                "assigned_by": names.get(row.assigned_by) if row.assigned_by else None,
            }
            for row in rows
        }

    def recent(self, ip: str, limit: int = 8) -> list[dict]:
        ip = _clean(ip)
        if not ip:
            return []
        rows = list(
            MachineDutyLogM.select()
            .where(MachineDutyLogM.ip == ip)
            .order_by(MachineDutyLogM.id.desc())
            .limit(limit)
        )
        rows.reverse()
        return [{"at": _stamp(row.created_at), "text": row.text} for row in rows]

    def roster(self, session: Session) -> list[dict]:
        self.get_user_action.run(session)
        rows = list(MachineDutyM.select())
        names = self._names(row.user_id for row in rows)
        return [{"ip": row.ip, "name": names.get(row.user_id) or "", "user_id": row.user_id} for row in rows]

    def coverage_for(self, user_id: int) -> list[dict]:
        try:
            user_id = int(user_id)
        except (TypeError, ValueError):
            return []
        rows = list(MachineDutyM.select().where(MachineDutyM.user_id == user_id))
        result = []
        for row in rows:
            catalog = MachineCatalogM.get_or_none(MachineCatalogM.ip == row.ip)
            result.append({
                "kind": "machine",
                "id": row.ip,
                "name": _clean(catalog.name) if catalog is not None else "",
                "label": self.label(row.ip),
                "since": _stamp(row.assigned_at),
            })
        return result

    def leave_owned(self, user_id: int, ip: str) -> dict:
        ip = _clean(ip)
        try:
            user_id = int(user_id)
        except (TypeError, ValueError):
            return {"cleared": False}
        row = MachineDutyM.get_or_none(MachineDutyM.ip == ip) if ip else None
        if row is None or row.user_id != user_id:
            return {"cleared": False}
        user = UserM.get_or_none(UserM.id == user_id)
        label = self.label(ip)
        MachineDutyM.delete().where(MachineDutyM.ip == ip).execute()
        self._log(ip, user_id, user_id, f"{_person_label(user)} left duty.")
        return {"cleared": True, "label": label}

    def tell(self, ip: str, text: str) -> bool:
        ip = _clean(ip)
        text = _clean(text)
        if not ip or not text:
            return False
        row = MachineDutyM.get_or_none(MachineDutyM.ip == ip)
        if row is None:
            return False
        return self.tell_user(row.user_id, text)

    def tell_user(self, user_id: int, text: str, card: dict | None = None) -> bool:
        text = _clean(text)
        if not text and not isinstance(card, dict):
            return False
        user = UserM.select().where(UserM.id == user_id).first()
        if user is None or not user.telegram_chat_id:
            return False
        return self._dm(int(user.telegram_chat_id), text, card if isinstance(card, dict) else None)

    def tell_everyone(self, text: str) -> set[int]:
        told = set()
        text = _clean(text)
        if not text:
            return told
        for row in MachineDutyM.select():
            if row.user_id in told:
                continue
            told.add(row.user_id)
            self.tell_user(row.user_id, text)
        return told

    def notify(self, session: Session, ip: str, subject: str, message: str) -> dict:
        self._service_only(session)
        return {"ok": self.tell(ip, _event_text(subject, message))}

    def rename_machine(self, old_ip: str, new_ip: str):
        old_ip = _clean(old_ip)
        new_ip = _clean(new_ip)
        if not old_ip or not new_ip or old_ip == new_ip:
            return
        MachineDutyM.delete().where(MachineDutyM.ip == new_ip).execute()
        MachineDutyLogM.delete().where(MachineDutyLogM.ip == new_ip).execute()
        MachineDutyM.update(ip=new_ip).where(MachineDutyM.ip == old_ip).execute()
        MachineDutyLogM.update(ip=new_ip).where(MachineDutyLogM.ip == old_ip).execute()

    def clear_machine(self, ip: str):
        ip = _clean(ip)
        if not ip:
            return
        row = MachineDutyM.get_or_none(MachineDutyM.ip == ip)
        if row is not None:
            user = UserM.get_or_none(UserM.id == row.user_id)
            self.tell_user(row.user_id, f"You are no longer on duty for {self.label(ip)}.\nThis machine was removed.")
            self._log(ip, row.user_id, None, f"{_person_label(user)} is off duty. The machine was removed.")
        MachineDutyM.delete().where(MachineDutyM.ip == ip).execute()

    def clear_user(self, user_id: int):
        self.release_user(user_id, "Your account was removed.")

    def release_user(self, user_id: int, reason: str):
        rows = list(MachineDutyM.select().where(MachineDutyM.user_id == user_id))
        if not rows:
            return
        user = UserM.get_or_none(UserM.id == user_id)
        reason = _clean(reason) or "Duty ended."
        for row in rows:
            self.tell_user(
                user_id,
                f"You are no longer on duty for {self.label(row.ip)}.\n{reason}",
            )
            self._log(row.ip, user_id, None, f"{_person_label(user)} is off duty. {reason}")
        MachineDutyM.delete().where(MachineDutyM.user_id == user_id).execute()

    def keep_user_machines(self, user_id: int, ips: list[str]):
        kept = [ip for ip in (_clean(item) for item in ips) if ip]
        query = MachineDutyM.select().where(MachineDutyM.user_id == user_id)
        if kept:
            query = query.where(MachineDutyM.ip.not_in(kept))
        rows = list(query)
        if not rows:
            return
        user = UserM.get_or_none(UserM.id == user_id)
        for row in rows:
            self.tell_user(
                user_id,
                f"You are no longer on duty for {self.label(row.ip)}.\nYou were removed from this machine's team.",
            )
            self._log(
                row.ip,
                user_id,
                None,
                f"{_person_label(user)} is off duty. Removed from the team.",
            )
        MachineDutyM.delete().where(MachineDutyM.ip << [row.ip for row in rows]).execute()

    def _names(self, user_ids) -> dict[int, str]:
        ids = [item for item in user_ids if isinstance(item, int)]
        if not ids:
            return {}
        names = {}
        for user in UserM.select().where(UserM.id << ids):
            names[user.id] = _clean(user.name) or _clean(user.username)
        return names

    def _log(self, ip: str, user_id, actor_id, text: str):
        text = _clean(text)
        if not ip or not text:
            return
        MachineDutyLogM.create(
            ip=ip,
            user_id=user_id if isinstance(user_id, int) else None,
            actor_id=actor_id if isinstance(actor_id, int) else None,
            text=text[:500],
            created_at=datetime.now(),
        )

    def label(self, ip: str) -> str:
        ip = _clean(ip)
        row = MachineCatalogM.get_or_none(MachineCatalogM.ip == ip) if ip else None
        name = _clean(row.name) if row is not None else ""
        if name and name != ip:
            return f"{name} ({ip})"
        return ip or "this machine"

    def _dm(self, chat_id: int, text: str, card: dict | None = None) -> bool:
        body = {"chat_id": int(chat_id), "text": (text or "")[:3500]}
        if isinstance(card, dict):
            body["card"] = card
        try:
            response = self._http.post(
                f"{self.alerts_url}/telegram/dm",
                json=body,
                timeout=20,
            )
            response.raise_for_status()
            payload = response.json()
            result = payload.get("result") if isinstance(payload, dict) else None
            if isinstance(result, dict) and result.get("ok") is False:
                return False
        except Exception:
            self._logger.exception("could not send a duty message to chat %s", chat_id)
            return False
        return True

    def _service_only(self, session: Session):
        session = self.get_user_action.run(session)
        account = session.account
        if not account or account.username not in getattr(self.user_repo, "_service_users", {}):
            raise CoreException(message="Access denied", reason=ERR_REASON_ACCESS_DENIED)
        return session
