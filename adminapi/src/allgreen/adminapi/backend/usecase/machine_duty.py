import random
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
from src.allgreen.adminapi.backend.repo.schema import (
    DUTY_ROLE_BACKUP,
    DUTY_ROLE_PRIMARY,
    MachineDutyLogM,
    MachineDutyM,
    UserM,
    UserMachineRolesM,
    database,
)
from src.allgreen.adminapi.backend.repo.user import DBUserRepo
from src.allgreen.adminapi.backend.repo.user_permission import UserPermissionRepo
from src.allgreen.adminapi.backend.usecase.check_account_permission import CheckAccountPermissionUseCase


class MachineDutyUseCase(Protocol):

    def assign(self, session: Session, ip: str, user_id: int, role: str | None = None) -> dict:
        ...

    def clear(self, session: Session, ip: str, user_id: int | None = None) -> dict:
        ...

    def roles(self, ips: list[str]) -> dict[str, dict[int, str]]:
        ...

    def officer_user_ids(self, ips: list[str]) -> list[int]:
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

    def tell_user(self, user_id: int, text: str, card: dict | None = None, take: dict | None = None) -> bool:
        ...

    def tell_everyone(self, text: str) -> set[int]:
        ...

    def notify(self, session: Session, ip: str, subject: str, message: str, take: dict | None = None) -> dict:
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


def duty_role(value) -> str | None:
    """None means the caller did not choose; the assign rule picks primary or backup."""
    text = str(value or "").strip().lower()
    if not text:
        return None
    if text in (DUTY_ROLE_PRIMARY, DUTY_ROLE_BACKUP):
        return text
    raise CoreException(message="Duty role must be primary or backup")


def role_order(role: str) -> int:
    return 0 if role == DUTY_ROLE_PRIMARY else 1


def take_meta(take, **scope) -> dict | None:
    """Take button metadata for alerts. Scope comes from the server, never from the caller."""
    if not isinstance(take, dict):
        return None
    key = str(take.get("key") or "").strip()
    if not key:
        return None
    return {"key": key[:300], **scope}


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


def _lock(ip: str):
    database.execute_sql(
        "SELECT pg_advisory_xact_lock(%s)",
        (zlib.crc32(f"duty:{ip}".encode()) % (2 ** 31),),
    )


def _row_of(ip: str, user_id: int):
    return (MachineDutyM.ip == ip) & (MachineDutyM.user_id == user_id)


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

    def assign(self, session: Session, ip: str, user_id: int, role: str | None = None) -> dict:
        session = self.get_user_action.run(session)
        ip = _clean(ip)
        if not ip:
            raise CoreException(message="Machine address is required")
        try:
            user_id = int(user_id)
        except (TypeError, ValueError):
            raise CoreException(message="Choose a person on this machine")
        wanted = duty_role(role)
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

        demoted = None
        promoted = None
        with database.atomic():
            _lock(ip)
            rows = list(MachineDutyM.select().where(MachineDutyM.ip == ip))
            mine = next((row for row in rows if row.user_id == user_id), None)
            primary = next((row for row in rows if row.role == DUTY_ROLE_PRIMARY), None)
            if wanted is None:
                if mine is not None:
                    wanted = mine.role
                else:
                    wanted = DUTY_ROLE_BACKUP if primary is not None else DUTY_ROLE_PRIMARY
            if mine is not None and mine.role == wanted:
                return {
                    "ip": ip,
                    "user_id": user_id,
                    "role": wanted,
                    "previous": None,
                    "notified": False,
                    "already": True,
                }
            if wanted == DUTY_ROLE_PRIMARY:
                if primary is not None and primary.user_id != user_id:
                    MachineDutyM.update(role=DUTY_ROLE_BACKUP).where(_row_of(ip, primary.user_id)).execute()
                    demoted = primary.user_id
            elif mine is not None and mine.role == DUTY_ROLE_PRIMARY:
                others = [row for row in rows if row.user_id != user_id]
                if not others:
                    raise CoreException(message="Nobody else is on duty to become primary")
                MachineDutyM.update(role=DUTY_ROLE_BACKUP).where(_row_of(ip, user_id)).execute()
                promoted = random.choice(others).user_id
                MachineDutyM.update(role=DUTY_ROLE_PRIMARY).where(_row_of(ip, promoted)).execute()
            now = datetime.now()
            if mine is None:
                MachineDutyM.insert(
                    ip=ip, user_id=user_id, role=wanted, assigned_by=caller_id, assigned_at=now,
                ).execute()
            else:
                MachineDutyM.update(
                    role=wanted, assigned_by=caller_id, assigned_at=now,
                ).where(_row_of(ip, user_id)).execute()

        took_it = caller_id == user_id
        label = self.label(ip)
        who = _person_label(target)
        by_line = "You took this duty." if took_it else f"Assigned by: {actor_name(session)}."
        lines = [f"You are now on {wanted} duty for {label}."]
        previous = None
        if demoted is not None:
            previous_user = UserM.get_or_none(UserM.id == demoted)
            previous = {
                "id": demoted,
                "name": _clean(previous_user.name) if previous_user else "",
                "username": _clean(previous_user.username) if previous_user else "",
            }
            lines.append(f"Previous primary: {_person_label(previous_user)}. They stay on duty as backup.")
        elif wanted == DUTY_ROLE_PRIMARY:
            lines.append("Nobody was primary before you.")
        elif promoted is not None:
            lines.append(f"{_person_label(UserM.get_or_none(UserM.id == promoted))} is primary now.")
        elif primary is not None and primary.user_id != user_id:
            lines.append(f"Primary: {_person_label(UserM.get_or_none(UserM.id == primary.user_id))}.")
        lines.append(by_line)
        notified = self.tell_user(user_id, "\n".join(lines))
        if demoted is not None:
            handoff = f"{who} took primary duty." if took_it else \
                f"{who} is primary now.\nAssigned by: {actor_name(session)}."
            self.tell_user(demoted, f"You are now on backup duty for {label}.\n{handoff}")
        if promoted is not None:
            self.tell_user(promoted, f"You are now on primary duty for {label}.\n{who} moved to backup.")
            promoted_user = UserM.get_or_none(UserM.id == promoted)
            self._log(ip, promoted, caller_id, f"{_person_label(promoted_user)} became primary.")
        if took_it:
            self._log(ip, user_id, caller_id, f"{who} took {wanted} duty.")
        else:
            self._log(ip, user_id, caller_id, f"{who} was made {wanted} by {actor_name(session)}.")
        return {
            "ip": ip,
            "user_id": user_id,
            "role": wanted,
            "previous": previous,
            "notified": notified,
            "already": False,
        }

    def clear(self, session: Session, ip: str, user_id: int | None = None) -> dict:
        session = self.get_user_action.run(session)
        ip = _clean(ip)
        if not ip:
            raise CoreException(message="Machine address is required")
        account = session.account
        caller_id = account.id if account is not None and isinstance(account.id, int) else None
        if user_id in (None, ""):
            user_id = caller_id
        try:
            user_id = int(user_id)
        except (TypeError, ValueError):
            raise CoreException(message="Choose a person on duty")
        row = MachineDutyM.get_or_none(_row_of(ip, user_id))
        if row is None:
            return {"cleared": False, "notified": False}
        if caller_id != row.user_id:
            self.check_permissions_uc.check_permission(session, USER_PERMISSION_ASSIGN_MACHINE_DUTY)
        user = UserM.get_or_none(UserM.id == row.user_id)
        label = self.label(ip)
        if caller_id == row.user_id:
            text = f"You are no longer on duty for {label}.\nYou left this duty."
            note = f"{_person_label(user)} left {row.role} duty."
        else:
            text = f"You are no longer on duty for {label}.\nCleared by: {actor_name(session)}."
            note = f"{_person_label(user)} was taken off {row.role} duty by {actor_name(session)}."
        notified = self.tell_user(row.user_id, text)
        promoted = self._remove(row, caller_id, note)
        return {"cleared": True, "notified": notified, "promoted": promoted}

    def roles(self, ips: list[str]) -> dict[str, dict[int, str]]:
        cleaned = [ip for ip in (_clean(item) for item in ips or []) if ip]
        if not cleaned:
            return {}
        found: dict[str, dict[int, str]] = {}
        for row in MachineDutyM.select().where(MachineDutyM.ip << cleaned):
            found.setdefault(row.ip, {})[row.user_id] = row.role
        return found

    def officer_user_ids(self, ips: list[str]) -> list[int]:
        ids = []
        for officers in self.roles(ips).values():
            for user_id, role in sorted(officers.items(), key=lambda item: role_order(item[1])):
                if user_id not in ids:
                    ids.append(user_id)
        return ids

    def details(self, ips: list[str]) -> dict[str, dict]:
        cleaned = [ip for ip in (_clean(item) for item in ips or []) if ip]
        if not cleaned:
            return {}
        rows = list(MachineDutyM.select().where(MachineDutyM.ip << cleaned))
        user_ids = {row.user_id for row in rows}
        user_ids.update(row.assigned_by for row in rows if row.assigned_by)
        names = self._names(user_ids)
        grouped: dict[str, list] = {}
        for row in rows:
            grouped.setdefault(row.ip, []).append(row)
        result = {}
        for ip, items in grouped.items():
            items.sort(key=lambda row: (role_order(row.role), row.assigned_at or datetime.min))
            primary = next((row for row in items if row.role == DUTY_ROLE_PRIMARY), None)
            result[ip] = {
                "user_id": primary.user_id if primary else None,
                "since": _stamp(primary.assigned_at) if primary else None,
                "assigned_by": names.get(primary.assigned_by) if primary and primary.assigned_by else None,
                "officers": [
                    {
                        "user_id": row.user_id,
                        "role": row.role,
                        "since": _stamp(row.assigned_at),
                        "assigned_by": names.get(row.assigned_by) if row.assigned_by else None,
                    }
                    for row in items
                ],
            }
        return result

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
        rows = sorted(MachineDutyM.select(), key=lambda row: (row.ip, role_order(row.role)))
        names = self._names(row.user_id for row in rows)
        return [
            {"ip": row.ip, "name": names.get(row.user_id) or "", "user_id": row.user_id, "role": row.role}
            for row in rows
        ]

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
                "role": row.role,
                "since": _stamp(row.assigned_at),
            })
        return result

    def leave_owned(self, user_id: int, ip: str) -> dict:
        ip = _clean(ip)
        try:
            user_id = int(user_id)
        except (TypeError, ValueError):
            return {"cleared": False}
        row = MachineDutyM.get_or_none(_row_of(ip, user_id)) if ip else None
        if row is None:
            return {"cleared": False}
        user = UserM.get_or_none(UserM.id == user_id)
        label = self.label(ip)
        self._remove(row, user_id, f"{_person_label(user)} left {row.role} duty.")
        return {"cleared": True, "label": label}

    def tell(self, ip: str, text: str) -> bool:
        ip = _clean(ip)
        text = _clean(text)
        if not ip or not text:
            return False
        sent = False
        for user_id in self.officer_user_ids([ip]):
            sent = self.tell_user(user_id, text) or sent
        return sent

    def tell_user(self, user_id: int, text: str, card: dict | None = None, take: dict | None = None) -> bool:
        text = _clean(text)
        if not text and not isinstance(card, dict):
            return False
        user = UserM.select().where(UserM.id == user_id).first()
        if user is None or not user.telegram_chat_id:
            return False
        return self._dm(
            int(user.telegram_chat_id),
            text,
            card if isinstance(card, dict) else None,
            take if isinstance(take, dict) else None,
        )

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

    def notify(self, session: Session, ip: str, subject: str, message: str, take: dict | None = None) -> dict:
        self._service_only(session)
        ip = _clean(ip)
        text = _event_text(subject, message)
        if not ip or not text:
            return {"ok": False}
        meta = take_meta(take, kind="machine", ip=ip)
        sent = False
        for user_id in self.officer_user_ids([ip]):
            sent = self.tell_user(user_id, text, None, meta) or sent
        return {"ok": sent}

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
        label = self.label(ip)
        for row in MachineDutyM.select().where(MachineDutyM.ip == ip):
            user = UserM.get_or_none(UserM.id == row.user_id)
            self.tell_user(row.user_id, f"You are no longer on duty for {label}.\nThis machine was removed.")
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
            self._remove(row, None, f"{_person_label(user)} is off duty. {reason}")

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
            self._remove(row, None, f"{_person_label(user)} is off duty. Removed from the team.")

    def _remove(self, row, actor_id, note: str) -> int | None:
        """Delete one officer. A primary who leaves hands primary duty to a random backup."""
        promoted = None
        with database.atomic():
            _lock(row.ip)
            MachineDutyM.delete().where(_row_of(row.ip, row.user_id)).execute()
            has_primary = MachineDutyM.select().where(
                (MachineDutyM.ip == row.ip) & (MachineDutyM.role == DUTY_ROLE_PRIMARY)
            ).exists()
            if not has_primary:
                backups = list(MachineDutyM.select().where(
                    (MachineDutyM.ip == row.ip) & (MachineDutyM.role == DUTY_ROLE_BACKUP)
                ))
                if backups:
                    promoted = random.choice(backups).user_id
                    MachineDutyM.update(role=DUTY_ROLE_PRIMARY).where(_row_of(row.ip, promoted)).execute()
        self._log(row.ip, row.user_id, actor_id, note)
        if promoted is not None:
            gone = _person_label(UserM.get_or_none(UserM.id == row.user_id)) or "The previous primary"
            self.tell_user(
                promoted,
                f"You are now on primary duty for {self.label(row.ip)}.\n{gone} is no longer on duty. You were backup.",
            )
            self._log(
                row.ip, promoted, None,
                f"{_person_label(UserM.get_or_none(UserM.id == promoted))} became primary.",
            )
        return promoted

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

    def _dm(self, chat_id: int, text: str, card: dict | None = None, take: dict | None = None) -> bool:
        body = {"chat_id": int(chat_id), "text": (text or "")[:3500]}
        if isinstance(card, dict):
            body["card"] = card
        if isinstance(take, dict):
            body["take"] = take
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
