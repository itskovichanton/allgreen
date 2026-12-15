import zlib
from datetime import datetime
from typing import Protocol

from peewee import fn
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException, ERR_REASON_ACCESS_DENIED
from src.mybootstrap_pyauth_itskovichanton.entities import Session
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction

from src.allgreen.adminapi.backend.entity.common import (
    USER_PERMISSION_ASSIGN_SERVICE_DUTY,
    USER_PERMISSION_TAKE_SERVICE_DUTY,
)
from src.allgreen.adminapi.backend.repo.schema import (
    DictUserPermissionM,
    ServiceDutyM,
    ServiceM,
    UserM,
    UserPermissionM,
    UserServiceRolesM,
    database,
)
from src.allgreen.adminapi.backend.repo.user import DBUserRepo
from src.allgreen.adminapi.backend.repo.user_permission import UserPermissionRepo
from src.allgreen.adminapi.backend.usecase.check_account_permission import CheckAccountPermissionUseCase
from src.allgreen.adminapi.backend.usecase.machine_duty import MachineDutyUseCase, actor_name


class ServiceDutyUseCase(Protocol):

    def assign(self, session: Session, service_id: int, user_id: int) -> dict:
        ...

    def clear(self, session: Session, service_id: int) -> dict:
        ...

    def details(self, service_ids: list[int]) -> dict[int, dict]:
        ...

    def taker_ids(self, user_ids: list[int]) -> set[int]:
        ...

    def roster(self, session: Session) -> list[dict]:
        ...

    def coverage_for(self, user_id: int) -> list[dict]:
        ...

    def leave_owned(self, user_id: int, service_id: int) -> dict:
        ...

    def deliver(self, service: str, text: str, machine_ips: list[str] | None = None) -> bool:
        ...

    def notify(self, session: Session, service: str, subject: str, message: str,
               machine_ips: list[str] | None = None, card: dict | None = None) -> dict:
        ...

    def tell_everyone(self, text: str, skip: set[int] | None = None) -> set[int]:
        ...

    def ensure_singleton(self, service_id: int):
        ...

    def release_user(self, user_id: int, reason: str):
        ...

    def keep_user_services(self, user_id: int, service_ids: list[int]):
        ...

    def label(self, service_id: int) -> str:
        ...


def _clean(value) -> str:
    return str(value or "").strip()


def _lookup_keys(service: str) -> list[str]:
    """Names that can point at one catalog service.

    A checklist calls with the unit, ``allgreen__name_example__env_prod__....service``.
    A health card calls with ``example-prod``. Duty is stored on ``example``.
    """
    keys = []

    def add(value: str):
        value = _clean(value).lower()
        if value and value not in keys:
            keys.append(value)

    raw = _clean(service)
    add(raw)
    text = raw
    if text.endswith(".service"):
        text = text[:-len(".service")]
    body = text[len("allgreen__"):] if text.lower().startswith("allgreen__") else text
    for part in body.split("__"):
        if part.lower().startswith("name_") and len(part) > 5:
            add(part[5:])
    head, _, tail = raw.lower().rpartition("-")
    if tail in {"prod", "dev", "test", "stage", "staging"}:
        add(head)
    return keys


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


def _service_id(value) -> int:
    try:
        service_id = int(value)
    except (TypeError, ValueError):
        raise CoreException(message="Choose a service")
    if service_id <= 0:
        raise CoreException(message="Choose a service")
    return service_id


@bean
class ServiceDutyUseCaseImpl(ServiceDutyUseCase):
    check_permissions_uc: CheckAccountPermissionUseCase
    get_user_action: GetUserAction
    user_repo: DBUserRepo
    user_permission_repo: UserPermissionRepo
    machine_duty_uc: MachineDutyUseCase

    def assign(self, session: Session, service_id: int, user_id: int) -> dict:
        session = self.get_user_action.run(session)
        service_id = _service_id(service_id)
        try:
            user_id = int(user_id)
        except (TypeError, ValueError):
            raise CoreException(message="Choose a person on this service")
        service = ServiceM.get_or_none(ServiceM.id == service_id)
        if service is None:
            raise CoreException(message="Service does not exist")
        target = UserM.select().where((UserM.id == user_id) & UserM.deleted_at.is_null()).first()
        if target is None:
            raise CoreException(message="User does not exist")
        on_team = UserServiceRolesM.select().where(
            (UserServiceRolesM.user_id == user_id) & (UserServiceRolesM.service_id == service_id)
        ).first()
        if on_team is None:
            raise CoreException(message="This person is not on the service team")
        if not self.user_permission_repo.has_permission(user_id, USER_PERMISSION_TAKE_SERVICE_DUTY):
            raise CoreException(message="This person cannot take service duty")

        account = session.account
        caller_id = account.id if account is not None and isinstance(account.id, int) else None
        if caller_id == user_id:
            self.check_permissions_uc.check_any(
                session, USER_PERMISSION_TAKE_SERVICE_DUTY, USER_PERMISSION_ASSIGN_SERVICE_DUTY,
            )
        else:
            self.check_permissions_uc.check_permission(session, USER_PERMISSION_ASSIGN_SERVICE_DUTY)

        with database.atomic():
            database.execute_sql(
                "SELECT pg_advisory_xact_lock(%s)",
                (zlib.crc32(f"service-duty:{service_id}".encode()) % (2 ** 31),),
            )
            current = ServiceDutyM.get_or_none(ServiceDutyM.service_id == service_id)
            if current is not None and current.user_id == user_id:
                return {
                    "service_id": service_id,
                    "user_id": user_id,
                    "previous": None,
                    "notified": False,
                    "already": True,
                }
            previous = None
            previous_label = ""
            if current is not None:
                previous_user = UserM.get_or_none(UserM.id == current.user_id)
                previous = {
                    "id": current.user_id,
                    "name": _clean(previous_user.name) if previous_user else "",
                    "username": _clean(previous_user.username) if previous_user else "",
                }
                previous_label = _person_label(previous_user)
            ServiceDutyM.delete().where(ServiceDutyM.service_id == service_id).execute()
            ServiceDutyM.create(
                service_id=service_id,
                user_id=user_id,
                assigned_by=caller_id,
                assigned_at=datetime.now(),
            )

        took_it = caller_id == user_id
        label = self.label(service_id)
        lines = [f"You are now on duty for {label}."]
        if previous_label:
            lines.append(f"Previous duty: {previous_label}.")
        else:
            lines.append("Nobody was on duty before you.")
        if took_it:
            lines.append("You took this duty.")
        else:
            lines.append(f"Assigned by: {actor_name(session)}.")
        notified = self.machine_duty_uc.tell_user(user_id, "\n".join(lines))
        if previous and previous.get("id") not in (None, user_id):
            who = _person_label(target)
            if took_it:
                handoff = f"{who} took duty on {label}."
            else:
                handoff = f"{who} is now on duty for {label}.\nAssigned by: {actor_name(session)}."
            self.machine_duty_uc.tell_user(previous["id"], f"You are no longer on duty for {label}.\n{handoff}")
        return {
            "service_id": service_id,
            "user_id": user_id,
            "previous": previous,
            "notified": notified,
            "already": False,
        }

    def clear(self, session: Session, service_id: int) -> dict:
        session = self.get_user_action.run(session)
        service_id = _service_id(service_id)
        row = ServiceDutyM.get_or_none(ServiceDutyM.service_id == service_id)
        if row is None:
            return {"cleared": False, "notified": False}
        account = session.account
        caller_id = account.id if account is not None and isinstance(account.id, int) else None
        if caller_id != row.user_id:
            self.check_permissions_uc.check_permission(session, USER_PERMISSION_ASSIGN_SERVICE_DUTY)
        label = self.label(service_id)
        if caller_id == row.user_id:
            text = f"You are no longer on duty for {label}.\nYou left this duty."
        else:
            text = f"You are no longer on duty for {label}.\nCleared by: {actor_name(session)}."
        notified = self.machine_duty_uc.tell_user(row.user_id, text)
        ServiceDutyM.delete().where(ServiceDutyM.service_id == service_id).execute()
        return {"cleared": True, "notified": notified}

    def details(self, service_ids: list[int]) -> dict[int, dict]:
        cleaned = []
        for item in service_ids or []:
            try:
                service_id = int(item)
            except (TypeError, ValueError):
                continue
            if service_id > 0:
                cleaned.append(service_id)
        if not cleaned:
            return {}
        rows = list(ServiceDutyM.select().where(ServiceDutyM.service_id << cleaned))
        user_ids = {row.user_id for row in rows}
        user_ids.update(row.assigned_by for row in rows if row.assigned_by)
        names = self._names(user_ids)
        return {
            row.service_id: {
                "user_id": row.user_id,
                "since": _stamp(row.assigned_at),
                "assigned_by": names.get(row.assigned_by) if row.assigned_by else None,
            }
            for row in rows
        }

    def taker_ids(self, user_ids: list[int]) -> set[int]:
        ids = []
        for item in user_ids or []:
            try:
                user_id = int(item)
            except (TypeError, ValueError):
                continue
            if user_id > 0:
                ids.append(user_id)
        if not ids:
            return set()
        perm = DictUserPermissionM.get_or_none(DictUserPermissionM.name == USER_PERMISSION_TAKE_SERVICE_DUTY)
        if perm is None:
            return set()
        rows = UserPermissionM.select(UserPermissionM.user_id).where(
            (UserPermissionM.permission_id == perm.id) & (UserPermissionM.user_id << ids)
        )
        return {row.user_id for row in rows}

    def roster(self, session: Session) -> list[dict]:
        self.get_user_action.run(session)
        rows = list(ServiceDutyM.select())
        if not rows:
            return []
        names = self._names(row.user_id for row in rows)
        services = {
            row.id: row
            for row in ServiceM.select().where(ServiceM.id << [item.service_id for item in rows])
        }
        result = []
        for row in rows:
            service = services.get(row.service_id)
            result.append({
                "service_id": row.service_id,
                "service": _clean(service.name) if service is not None else "",
                "deploy_name": _clean(service.deploy_name) if service is not None else "",
                "name": names.get(row.user_id) or "",
                "user_id": row.user_id,
            })
        return result

    def coverage_for(self, user_id: int) -> list[dict]:
        try:
            user_id = int(user_id)
        except (TypeError, ValueError):
            return []
        rows = list(ServiceDutyM.select().where(ServiceDutyM.user_id == user_id))
        if not rows:
            return []
        services = {
            row.id: row
            for row in ServiceM.select().where(ServiceM.id << [item.service_id for item in rows])
        }
        result = []
        for row in rows:
            service = services.get(row.service_id)
            result.append({
                "kind": "service",
                "id": row.service_id,
                "name": _clean(service.name) if service is not None else "",
                "deploy_name": _clean(service.deploy_name) if service is not None else "",
                "title": _clean(service.title) if service is not None else "",
                "label": self.label(row.service_id),
                "since": _stamp(row.assigned_at),
            })
        return result

    def leave_owned(self, user_id: int, service_id: int) -> dict:
        try:
            user_id = int(user_id)
            service_id = int(service_id)
        except (TypeError, ValueError):
            return {"cleared": False}
        row = ServiceDutyM.get_or_none(ServiceDutyM.service_id == service_id)
        if row is None or row.user_id != user_id:
            return {"cleared": False}
        label = self.label(service_id)
        ServiceDutyM.delete().where(ServiceDutyM.service_id == service_id).execute()
        return {"cleared": True, "label": label}

    def deliver(self, service: str, text: str, machine_ips: list[str] | None = None) -> bool:
        text = _clean(text)
        if not text:
            return False
        officer = self._officer(service)
        if officer is not None:
            return self.machine_duty_uc.tell_user(officer.user_id, text)
        return self._tell_machines(text, machine_ips)

    def notify(self, session: Session, service: str, subject: str, message: str,
               machine_ips: list[str] | None = None, card: dict | None = None) -> dict:
        self._service_only(session)
        text = _event_text(subject, message)
        if isinstance(card, dict):
            return {"ok": self._deliver_card(service, text, machine_ips, card)}
        return {"ok": self.deliver(service, text, machine_ips)}

    def _deliver_card(self, service: str, text: str, machine_ips: list[str] | None, card: dict) -> bool:
        if not text and not card.get("dismiss"):
            return False
        officer = self._officer(service)
        if officer is not None:
            return self.machine_duty_uc.tell_user(officer.user_id, text, card)
        return self._tell_machines(text, machine_ips, card)

    def tell_everyone(self, text: str, skip: set[int] | None = None) -> set[int]:
        told = set(skip or ())
        text = _clean(text)
        if not text:
            return told
        for row in ServiceDutyM.select():
            if row.user_id in told:
                continue
            told.add(row.user_id)
            self.machine_duty_uc.tell_user(row.user_id, text)
        return told

    def ensure_singleton(self, service_id: int):
        try:
            service_id = int(service_id)
        except (TypeError, ValueError):
            return
        if service_id <= 0:
            return
        people = self._team_ids(service_id)
        if len(people) != 1:
            return
        user_id = people[0]
        if not self.user_permission_repo.has_permission(user_id, USER_PERMISSION_TAKE_SERVICE_DUTY):
            return
        if ServiceDutyM.get_or_none(ServiceDutyM.service_id == service_id) is not None:
            return
        ServiceDutyM.create(
            service_id=service_id,
            user_id=user_id,
            assigned_by=user_id,
            assigned_at=datetime.now(),
        )
        self.machine_duty_uc.tell_user(
            user_id,
            f"You are now on duty for {self.label(service_id)}.\nYou are the only person on this service team.",
        )

    def release_user(self, user_id: int, reason: str):
        rows = list(ServiceDutyM.select().where(ServiceDutyM.user_id == user_id))
        if not rows:
            return
        reason = _clean(reason) or "Duty ended."
        for row in rows:
            self.machine_duty_uc.tell_user(
                user_id,
                f"You are no longer on duty for {self.label(row.service_id)}.\n{reason}",
            )
        ServiceDutyM.delete().where(ServiceDutyM.user_id == user_id).execute()

    def keep_user_services(self, user_id: int, service_ids: list[int]):
        kept = []
        for item in service_ids or []:
            try:
                service_id = int(item)
            except (TypeError, ValueError):
                continue
            if service_id > 0 and service_id not in kept:
                kept.append(service_id)
        query = ServiceDutyM.select().where(ServiceDutyM.user_id == user_id)
        if kept:
            query = query.where(ServiceDutyM.service_id.not_in(kept))
        rows = list(query)
        if not rows:
            return
        for row in rows:
            self.machine_duty_uc.tell_user(
                user_id,
                f"You are no longer on duty for {self.label(row.service_id)}.\nYou were removed from this service's team.",
            )
        ServiceDutyM.delete().where(ServiceDutyM.service_id << [row.service_id for row in rows]).execute()

    def label(self, service_id: int) -> str:
        row = ServiceM.get_or_none(ServiceM.id == service_id)
        if row is None:
            return "this service"
        title = _clean(row.title)
        name = _clean(row.name)
        if title and name and title.lower() != name.lower():
            return f"{title} ({name})"
        return title or name or "this service"

    def _officer(self, service: str):
        row = self._find(service)
        if row is None:
            return None
        return ServiceDutyM.get_or_none(ServiceDutyM.service_id == row.id)

    def _find(self, service: str):
        keys = _lookup_keys(service)
        if not keys:
            return None
        rows = list(ServiceM.select().where(
            fn.Lower(ServiceM.name).in_(keys) | fn.Lower(ServiceM.deploy_name).in_(keys)
        ))
        by_name = {_clean(row.name).lower(): row for row in rows}
        by_deploy = {_clean(row.deploy_name).lower(): row for row in rows if _clean(row.deploy_name)}
        for key in keys:
            if key in by_name:
                return by_name[key]
        for key in keys:
            if key in by_deploy:
                return by_deploy[key]
        return None

    def _team_ids(self, service_id: int) -> list[int]:
        rows = (UserServiceRolesM
                .select(UserServiceRolesM.user_id)
                .where(UserServiceRolesM.service_id == service_id)
                .distinct())
        ids = []
        for row in rows:
            if isinstance(row.user_id, int) and row.user_id not in ids:
                ids.append(row.user_id)
        return ids

    def _tell_machines(self, text: str, machine_ips: list[str] | None, card: dict | None = None) -> bool:
        ips = []
        for item in machine_ips or []:
            ip = _clean(item)
            if ip and ip not in ips:
                ips.append(ip)
        if not ips:
            return False
        if not text and not isinstance(card, dict):
            return False
        sent = False
        seen = set()
        for user_id in self.machine_duty_uc.officer_ids(ips).values():
            if user_id in seen:
                continue
            seen.add(user_id)
            sent = self.machine_duty_uc.tell_user(user_id, text, card) or sent
        return sent

    def _names(self, user_ids) -> dict[int, str]:
        ids = [item for item in user_ids if isinstance(item, int)]
        if not ids:
            return {}
        names = {}
        for user in UserM.select().where(UserM.id << ids):
            names[user.id] = _clean(user.name) or _clean(user.username)
        return names

    def _service_only(self, session: Session):
        session = self.get_user_action.run(session)
        account = session.account
        if not account or account.username not in getattr(self.user_repo, "_service_users", {}):
            raise CoreException(message="Access denied", reason=ERR_REASON_ACCESS_DENIED)
        return session
