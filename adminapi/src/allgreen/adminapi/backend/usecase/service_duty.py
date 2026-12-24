import random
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
    DUTY_ROLE_BACKUP,
    DUTY_ROLE_PRIMARY,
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
from src.allgreen.adminapi.backend.usecase.machine_duty import (
    MachineDutyUseCase,
    actor_name,
    duty_role,
    role_order,
    take_meta,
)


class ServiceDutyUseCase(Protocol):

    def assign(self, session: Session, service_id: int, user_id: int, role: str | None = None) -> dict:
        ...

    def clear(self, session: Session, service_id: int, user_id: int | None = None) -> dict:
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
               machine_ips: list[str] | None = None, card: dict | None = None, take: dict | None = None) -> dict:
        ...

    def take_role(self, user_id: int, service: str, machine_ips: list[str] | None = None) -> dict | None:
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


def _lock(service_id: int):
    database.execute_sql(
        "SELECT pg_advisory_xact_lock(%s)",
        (zlib.crc32(f"service-duty:{service_id}".encode()) % (2 ** 31),),
    )


def _row_of(service_id: int, user_id: int):
    return (ServiceDutyM.service_id == service_id) & (ServiceDutyM.user_id == user_id)


def _ips(machine_ips) -> list[str]:
    ips = []
    for item in machine_ips or []:
        ip = _clean(item)
        if ip and ip not in ips:
            ips.append(ip)
    return ips


@bean
class ServiceDutyUseCaseImpl(ServiceDutyUseCase):
    check_permissions_uc: CheckAccountPermissionUseCase
    get_user_action: GetUserAction
    user_repo: DBUserRepo
    user_permission_repo: UserPermissionRepo
    machine_duty_uc: MachineDutyUseCase

    def assign(self, session: Session, service_id: int, user_id: int, role: str | None = None) -> dict:
        session = self.get_user_action.run(session)
        service_id = _service_id(service_id)
        try:
            user_id = int(user_id)
        except (TypeError, ValueError):
            raise CoreException(message="Choose a person on this service")
        wanted = duty_role(role)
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

        demoted = None
        promoted = None
        with database.atomic():
            _lock(service_id)
            rows = list(ServiceDutyM.select().where(ServiceDutyM.service_id == service_id))
            mine = next((row for row in rows if row.user_id == user_id), None)
            primary = next((row for row in rows if row.role == DUTY_ROLE_PRIMARY), None)
            if wanted is None:
                if mine is not None:
                    wanted = mine.role
                else:
                    wanted = DUTY_ROLE_BACKUP if primary is not None else DUTY_ROLE_PRIMARY
            if mine is not None and mine.role == wanted:
                return {
                    "service_id": service_id,
                    "user_id": user_id,
                    "role": wanted,
                    "previous": None,
                    "notified": False,
                    "already": True,
                }
            if wanted == DUTY_ROLE_PRIMARY:
                if primary is not None and primary.user_id != user_id:
                    ServiceDutyM.update(role=DUTY_ROLE_BACKUP).where(
                        _row_of(service_id, primary.user_id)).execute()
                    demoted = primary.user_id
            elif mine is not None and mine.role == DUTY_ROLE_PRIMARY:
                others = [row for row in rows if row.user_id != user_id]
                if not others:
                    raise CoreException(message="Nobody else is on duty to become primary")
                ServiceDutyM.update(role=DUTY_ROLE_BACKUP).where(_row_of(service_id, user_id)).execute()
                promoted = random.choice(others).user_id
                ServiceDutyM.update(role=DUTY_ROLE_PRIMARY).where(_row_of(service_id, promoted)).execute()
            now = datetime.now()
            if mine is None:
                ServiceDutyM.insert(
                    service_id=service_id, user_id=user_id, role=wanted, assigned_by=caller_id, assigned_at=now,
                ).execute()
            else:
                ServiceDutyM.update(
                    role=wanted, assigned_by=caller_id, assigned_at=now,
                ).where(_row_of(service_id, user_id)).execute()

        took_it = caller_id == user_id
        label = self.label(service_id)
        who = _person_label(target)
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
        lines.append("You took this duty." if took_it else f"Assigned by: {actor_name(session)}.")
        notified = self.machine_duty_uc.tell_user(user_id, "\n".join(lines))
        if demoted is not None:
            handoff = f"{who} took primary duty." if took_it else \
                f"{who} is primary now.\nAssigned by: {actor_name(session)}."
            self.machine_duty_uc.tell_user(demoted, f"You are now on backup duty for {label}.\n{handoff}")
        if promoted is not None:
            self.machine_duty_uc.tell_user(
                promoted, f"You are now on primary duty for {label}.\n{who} moved to backup.",
            )
        return {
            "service_id": service_id,
            "user_id": user_id,
            "role": wanted,
            "previous": previous,
            "notified": notified,
            "already": False,
        }

    def clear(self, session: Session, service_id: int, user_id: int | None = None) -> dict:
        session = self.get_user_action.run(session)
        service_id = _service_id(service_id)
        account = session.account
        caller_id = account.id if account is not None and isinstance(account.id, int) else None
        if user_id in (None, ""):
            user_id = caller_id
        try:
            user_id = int(user_id)
        except (TypeError, ValueError):
            raise CoreException(message="Choose a person on duty")
        row = ServiceDutyM.get_or_none(_row_of(service_id, user_id))
        if row is None:
            return {"cleared": False, "notified": False}
        if caller_id != row.user_id:
            self.check_permissions_uc.check_permission(session, USER_PERMISSION_ASSIGN_SERVICE_DUTY)
        label = self.label(service_id)
        if caller_id == row.user_id:
            text = f"You are no longer on duty for {label}.\nYou left this duty."
        else:
            text = f"You are no longer on duty for {label}.\nCleared by: {actor_name(session)}."
        notified = self.machine_duty_uc.tell_user(row.user_id, text)
        promoted = self._remove(row)
        return {"cleared": True, "notified": notified, "promoted": promoted}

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
        grouped: dict[int, list] = {}
        for row in rows:
            grouped.setdefault(row.service_id, []).append(row)
        result = {}
        for service_id, items in grouped.items():
            items.sort(key=lambda row: (role_order(row.role), row.assigned_at or datetime.min))
            primary = next((row for row in items if row.role == DUTY_ROLE_PRIMARY), None)
            result[service_id] = {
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
        rows = sorted(ServiceDutyM.select(), key=lambda row: (row.service_id, role_order(row.role)))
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
                "role": row.role,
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
                "role": row.role,
                "since": _stamp(row.assigned_at),
            })
        return result

    def leave_owned(self, user_id: int, service_id: int) -> dict:
        try:
            user_id = int(user_id)
            service_id = int(service_id)
        except (TypeError, ValueError):
            return {"cleared": False}
        row = ServiceDutyM.get_or_none(_row_of(service_id, user_id))
        if row is None:
            return {"cleared": False}
        label = self.label(service_id)
        self._remove(row)
        return {"cleared": True, "label": label}

    def deliver(self, service: str, text: str, machine_ips: list[str] | None = None) -> bool:
        text = _clean(text)
        if not text:
            return False
        return self._send(service, text, machine_ips)

    def notify(self, session: Session, service: str, subject: str, message: str,
               machine_ips: list[str] | None = None, card: dict | None = None, take: dict | None = None) -> dict:
        self._service_only(session)
        text = _event_text(subject, message)
        ips = _ips(machine_ips)
        if isinstance(card, dict):
            if not text and not card.get("dismiss"):
                return {"ok": False}
            card = dict(card)
            meta = take_meta(card.get("take"), kind="service", service=_clean(service), machine_ips=ips)
            if meta is None:
                card.pop("take", None)
            else:
                card["take"] = meta
            return {"ok": self._send(service, text, ips, card=card)}
        if not text:
            return {"ok": False}
        meta = take_meta(take, kind="service", service=_clean(service), machine_ips=ips)
        return {"ok": self._send(service, text, ips, take=meta)}

    def take_role(self, user_id: int, service: str, machine_ips: list[str] | None = None) -> dict | None:
        """The duty that lets this person take a service problem, or None.

        Service officers own it. Machine officers own it only while the service has no officers.
        """
        row = self._find(service)
        if row is not None:
            officers = {
                item.user_id: item.role
                for item in ServiceDutyM.select().where(ServiceDutyM.service_id == row.id)
            }
            if officers:
                role = officers.get(user_id)
                if role is None:
                    return None
                return {"role": role, "machine": False, "label": self.label(row.id)}
        ips = _ips(machine_ips)
        roles = self.machine_duty_uc.roles(ips)
        best = None
        for ip in ips:
            role = roles.get(ip, {}).get(user_id)
            if role and (best is None or role_order(role) < role_order(best[0])):
                best = (role, ip)
        if best is None:
            return None
        return {"role": best[0], "machine": True, "label": self.machine_duty_uc.label(best[1])}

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
        if ServiceDutyM.select().where(ServiceDutyM.service_id == service_id).exists():
            return
        ServiceDutyM.insert(
            service_id=service_id,
            user_id=user_id,
            role=DUTY_ROLE_PRIMARY,
            assigned_by=user_id,
            assigned_at=datetime.now(),
        ).execute()
        self.machine_duty_uc.tell_user(
            user_id,
            f"You are now on primary duty for {self.label(service_id)}.\nYou are the only person on this service team.",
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
            self._remove(row)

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
            self._remove(row)

    def label(self, service_id: int) -> str:
        row = ServiceM.get_or_none(ServiceM.id == service_id)
        if row is None:
            return "this service"
        title = _clean(row.title)
        name = _clean(row.name)
        if title and name and title.lower() != name.lower():
            return f"{title} ({name})"
        return title or name or "this service"

    def _remove(self, row) -> int | None:
        """Delete one officer. A primary who leaves hands primary duty to a random backup."""
        promoted = None
        with database.atomic():
            _lock(row.service_id)
            ServiceDutyM.delete().where(_row_of(row.service_id, row.user_id)).execute()
            has_primary = ServiceDutyM.select().where(
                (ServiceDutyM.service_id == row.service_id) & (ServiceDutyM.role == DUTY_ROLE_PRIMARY)
            ).exists()
            if not has_primary:
                backups = list(ServiceDutyM.select().where(
                    (ServiceDutyM.service_id == row.service_id) & (ServiceDutyM.role == DUTY_ROLE_BACKUP)
                ))
                if backups:
                    promoted = random.choice(backups).user_id
                    ServiceDutyM.update(role=DUTY_ROLE_PRIMARY).where(
                        _row_of(row.service_id, promoted)).execute()
        if promoted is not None:
            gone = _person_label(UserM.get_or_none(UserM.id == row.user_id)) or "The previous primary"
            self.machine_duty_uc.tell_user(
                promoted,
                f"You are now on primary duty for {self.label(row.service_id)}.\n"
                f"{gone} is no longer on duty. You were backup.",
            )
        return promoted

    def _officer_ids(self, service: str) -> list[int]:
        row = self._find(service)
        if row is None:
            return []
        rows = sorted(
            ServiceDutyM.select().where(ServiceDutyM.service_id == row.id),
            key=lambda item: role_order(item.role),
        )
        return [item.user_id for item in rows]

    def _send(self, service: str, text: str, machine_ips, card: dict | None = None,
              take: dict | None = None) -> bool:
        """Every service officer; with none, every machine officer of the given machines, once each."""
        recipients = self._officer_ids(service) or self.machine_duty_uc.officer_user_ids(_ips(machine_ips))
        sent = False
        for user_id in recipients:
            sent = self.machine_duty_uc.tell_user(user_id, text, card, take) or sent
        return sent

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
