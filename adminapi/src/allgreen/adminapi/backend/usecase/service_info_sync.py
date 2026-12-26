"""Catalog side of the allgreen/info.yml sync.

The UI calls sync. serviceapi reads the deploy, copies the files, and posts the card back to apply.
apply never calls serviceapi for the card, so the two cannot loop.
"""

from datetime import datetime, timezone
from typing import Protocol

from peewee import IntegrityError
from src.mybootstrap_core_itskovichanton.utils import clear_singleton_cache
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException
from src.mybootstrap_pyauth_itskovichanton.entities import Session
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction

from src.allgreen.adminapi.backend.apis.service_api import ServiceApi
from src.allgreen.adminapi.backend.entity.common import CATALOG_READ_PERMISSIONS, USER_PERMISSION_SERVICE_EDIT, Deploy
from src.allgreen.adminapi.backend.repo.schema import ServiceM, UserMachineRolesM, UserServiceRolesM, database
from src.allgreen.adminapi.backend.usecase.check_account_permission import CheckAccountPermissionUseCase
from src.allgreen.adminapi.backend.usecase.service_contacts import contact_rows, link_rows, workgroup_rows, \
    write_contacts, write_links, write_workgroups
from src.allgreen.adminapi.backend.usecase.service_duty import ServiceDutyUseCase
from src.allgreen.adminapi.backend.usecase.service_info_rules import SCALAR_FIELDS, clean_info, contact_key, \
    link_key, merge_items, parse_mode, scalar_updates, workgroup_key
from src.allgreen.adminapi.backend.usecase.service_links import _service_name
from src.allgreen.adminapi.backend.usecase.update_service import UpdateServiceUseCase, conflict_field, \
    conflict_message

_UNIQUE_FIELDS = ("title", "repo_url")


class ServiceInfoSyncUseCase(Protocol):

    def sync_state(self, session: Session, service: str) -> dict:
        ...

    def sync(self, session: Session, body: dict) -> dict:
        ...

    def apply(self, session: Session, body: dict) -> dict:
        ...

    def fill_empty_team(self, session: Session, body: dict) -> dict:
        ...


def _iso(value) -> str | None:
    return value.isoformat() if isinstance(value, datetime) else None


def _required_name(value) -> str:
    name = _service_name(value)
    if name is None:
        raise CoreException(message="Service name is required")
    return name


def machine_ip(value) -> str:
    if isinstance(value, dict):
        value = value.get("ip")
    text = str(value or "").strip()
    return text


def rows_for_empty_team(has_members: bool, machine_rows) -> list[tuple[int, str]]:
    """Copy the machine team only when the service team has nobody on it."""
    if has_members:
        return []
    copied = []
    seen = set()
    for item in machine_rows or []:
        if isinstance(item, dict):
            user_id = item.get("user_id")
            role = item.get("user_role")
        else:
            user_id = getattr(item, "user_id", None)
            role = getattr(item, "user_role", None)
        try:
            user_id = int(user_id)
        except (TypeError, ValueError):
            continue
        role = str(role or "").strip()
        if user_id <= 0 or not role:
            continue
        key = (user_id, role)
        if key in seen:
            continue
        seen.add(key)
        copied.append(key)
    return copied


@bean
class ServiceInfoSyncUseCaseImpl(ServiceInfoSyncUseCase):
    check_permissions_uc: CheckAccountPermissionUseCase
    get_user_action: GetUserAction
    update_service_uc: UpdateServiceUseCase
    service_api: ServiceApi
    service_duty_uc: ServiceDutyUseCase

    def sync_state(self, session: Session, service: str) -> dict:
        session = self.get_user_action.run(session)
        self.check_permissions_uc.check_any(session, *CATALOG_READ_PERMISSIONS)
        name = _required_name(service)
        row = ServiceM.select(ServiceM.id, ServiceM.info_synced_at).where(ServiceM.name == name).first()
        return {"exists": row is not None, "info_synced_at": _iso(row.info_synced_at) if row else None}

    def sync(self, session: Session, body: dict) -> dict:
        session = self.get_user_action.run(session)
        self.check_permissions_uc.check_permission(session, USER_PERMISSION_SERVICE_EDIT)
        name = _required_name((body or {}).get("service"))
        mode = parse_mode((body or {}).get("mode"))
        return self.service_api.sync_service_info(name, mode)

    def apply(self, session: Session, body: dict) -> dict:
        session = self.get_user_action.run(session)
        self.check_permissions_uc.check_permission(session, USER_PERMISSION_SERVICE_EDIT)
        name = _required_name((body or {}).get("service"))
        mode = parse_mode((body or {}).get("mode"))
        info = clean_info((body or {}).get("info"))

        row = ServiceM.select().where(ServiceM.name == name).first()
        created = row is None
        if created:
            row, skipped = self._create(session, name, info)
            updated = [field for field in SCALAR_FIELDS if info.get(field) and field not in skipped]
        else:
            card = {field: getattr(row, field) for field in SCALAR_FIELDS}
            updates = scalar_updates(card, info, mode)
            skipped = self._update(row.id, updates)
            updated = [field for field in updates if field not in skipped]

        lists = {}
        with database.atomic():
            for label, read, write, key in (
                    ("links", link_rows, write_links, link_key),
                    ("contacts", contact_rows, write_contacts, contact_key),
                    ("workgroups", workgroup_rows, write_workgroups, workgroup_key),
            ):
                before = read(row.id)
                after = merge_items(before, info[label], key, mode)
                before_keys = {key(item) for item in before}
                after_keys = {key(item) for item in after}
                if after != before:
                    write(row.id, after)
                lists[label] = {
                    "count": len(after),
                    "added": len(after_keys - before_keys),
                    "removed": len(before_keys - after_keys),
                }
            synced_at = datetime.now(timezone.utc)
            ServiceM.update(info_synced_at=synced_at).where(ServiceM.id == row.id).execute()
        team = self._copy_machine_team(row.id, self._machine_for(name, (body or {}).get("machine")))
        clear_singleton_cache(None)
        return {
            "service": name,
            "mode": mode,
            "created": created,
            "updated": updated,
            "skipped": skipped,
            "info_synced_at": synced_at.isoformat(),
            "team": team,
            **lists,
        }

    def fill_empty_team(self, session: Session, body: dict) -> dict:
        session = self.get_user_action.run(session)
        self.check_permissions_uc.check_permission(session, USER_PERMISSION_SERVICE_EDIT)
        name = _required_name((body or {}).get("service"))
        row = ServiceM.select(ServiceM.id).where(ServiceM.name == name).first()
        if row is None:
            return {"service": name, "copied": 0, "skipped": "no card"}
        team = self._copy_machine_team(row.id, self._machine_for(name, (body or {}).get("machine")))
        if team.get("copied"):
            clear_singleton_cache(None)
        return {"service": name, **team}

    def _create(self, session: Session, name: str, info: dict) -> tuple[ServiceM, list[str]]:
        """Title falls back to the service name and the repository to deploy://name when taken."""
        titles = [value for value in dict.fromkeys([info.get("title"), name]) if value]
        repos = [value for value in dict.fromkeys([info.get("repo_url"), f"deploy://{name}"]) if value]
        category = self.update_service_uc.category_for(name)
        title_at, repo_at = 0, 0
        skipped: list[str] = []
        while True:
            try:
                with database.atomic():
                    created = self.update_service_uc.create_row(
                        session=session,
                        name=name,
                        title=titles[title_at],
                        description=info.get("description") or "",
                        repo_url=repos[repo_at],
                        longread=info.get("longread") or "",
                        tags=info.get("tags") or [],
                        category=category,
                    )
                return created, skipped
            except IntegrityError as error:
                field = conflict_field(error)
                if field == "title" and title_at + 1 < len(titles):
                    title_at += 1
                elif field == "repo_url" and repo_at + 1 < len(repos):
                    repo_at += 1
                else:
                    raise CoreException(message=conflict_message(error))
                if field not in skipped:
                    skipped.append(field)

    def _machine_for(self, name: str, given) -> str:
        ip = machine_ip(given)
        if ip:
            return ip
        try:
            listing = self.service_api.search_deploys(Deploy(name=name), with_machines=False)
        except BaseException:
            return ""
        for deploy in getattr(listing, "deploys", None) or []:
            if (getattr(deploy, "name", None) or "").strip() != name:
                continue
            found = machine_ip(getattr(deploy, "machine", None))
            if found:
                return found
        return ""

    def _copy_machine_team(self, service_id: int, ip: str) -> dict:
        has_members = UserServiceRolesM.select().where(UserServiceRolesM.service_id == service_id).exists()
        if has_members:
            return {"copied": 0, "skipped": "team not empty"}
        if not ip:
            return {"copied": 0, "skipped": "no machine"}
        machine_rows = list(UserMachineRolesM.select().where(UserMachineRolesM.ip == ip))
        copied = rows_for_empty_team(False, machine_rows)
        if not copied:
            return {"copied": 0, "skipped": "machine team empty"}
        UserServiceRolesM.insert_many([
            {"service_id": service_id, "user_id": user_id, "user_role": role}
            for user_id, role in copied
        ]).execute()
        self.service_duty_uc.ensure_singleton(service_id)
        return {"copied": len(copied), "machine": ip}

    @staticmethod
    def _update(service_id: int, updates: dict) -> list[str]:
        """Write the fields. A title or repository URL another service holds is left as it was."""
        plain = {field: value for field, value in updates.items() if field not in _UNIQUE_FIELDS}
        if plain:
            ServiceM.update(**plain).where(ServiceM.id == service_id).execute()
        skipped = []
        for field in _UNIQUE_FIELDS:
            if field not in updates:
                continue
            try:
                with database.atomic():
                    ServiceM.update(**{field: updates[field]}).where(ServiceM.id == service_id).execute()
            except IntegrityError:
                skipped.append(field)
        return skipped
