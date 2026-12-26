"""Contacts and workgroups on a catalog service. They are not Allgreen accounts and not the Team."""

from typing import Protocol

from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException, \
    ERR_REASON_SERVER_RESPONDED_WITH_ERROR_NOT_FOUND
from src.mybootstrap_pyauth_itskovichanton.entities import Session
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction

from src.allgreen.adminapi.backend.entity.common import CATALOG_READ_PERMISSIONS, USER_PERMISSION_SERVICE_EDIT
from src.allgreen.adminapi.backend.repo.schema import ServiceContactM, ServiceLinkM, ServiceM, ServiceWorkgroupM
from src.allgreen.adminapi.backend.usecase.check_account_permission import CheckAccountPermissionUseCase
from src.allgreen.adminapi.backend.usecase.service_info_rules import contact_item, contact_key, strict_items, \
    workgroup_item, workgroup_key
from src.allgreen.adminapi.backend.usecase.service_links import _service_name

_NOT_FOUND = ERR_REASON_SERVER_RESPONDED_WITH_ERROR_NOT_FOUND


def link_rows(service_id: int) -> list[dict]:
    query = (ServiceLinkM
             .select()
             .where(ServiceLinkM.service == service_id)
             .order_by(ServiceLinkM.position, ServiceLinkM.id))
    return [{"title": row.title, "url": row.url} for row in query]


def contact_rows(service_id: int) -> list[dict]:
    query = (ServiceContactM
             .select()
             .where(ServiceContactM.service == service_id)
             .order_by(ServiceContactM.position, ServiceContactM.id))
    return [{"name": row.name, "description": row.description, "telegram": row.telegram} for row in query]


def workgroup_rows(service_id: int) -> list[dict]:
    query = (ServiceWorkgroupM
             .select()
             .where(ServiceWorkgroupM.service == service_id)
             .order_by(ServiceWorkgroupM.position, ServiceWorkgroupM.id))
    return [{"title": row.title, "telegram": row.telegram} for row in query]


def write_links(service_id: int, items: list[dict]) -> None:
    ServiceLinkM.delete().where(ServiceLinkM.service == service_id).execute()
    for position, item in enumerate(items):
        ServiceLinkM.create(service=service_id, title=item["title"], url=item["url"], position=position)


def write_contacts(service_id: int, items: list[dict]) -> None:
    ServiceContactM.delete().where(ServiceContactM.service == service_id).execute()
    for position, item in enumerate(items):
        ServiceContactM.create(service=service_id, name=item["name"], description=item.get("description"),
                               telegram=item.get("telegram"), position=position)


def write_workgroups(service_id: int, items: list[dict]) -> None:
    ServiceWorkgroupM.delete().where(ServiceWorkgroupM.service == service_id).execute()
    for position, item in enumerate(items):
        ServiceWorkgroupM.create(service=service_id, title=item["title"], telegram=item.get("telegram"),
                                 position=position)


class ServiceContactsUseCase(Protocol):

    def list_contacts(self, session: Session, service: str) -> list[dict]:
        ...

    def replace_contacts(self, session: Session, body: dict) -> list[dict]:
        ...

    def list_workgroups(self, session: Session, service: str) -> list[dict]:
        ...

    def replace_workgroups(self, session: Session, body: dict) -> list[dict]:
        ...


@bean
class ServiceContactsUseCaseImpl(ServiceContactsUseCase):
    check_permissions_uc: CheckAccountPermissionUseCase
    get_user_action: GetUserAction

    def list_contacts(self, session: Session, service: str) -> list[dict]:
        service_id = self._readable(session, service)
        return contact_rows(service_id) if service_id else []

    def replace_contacts(self, session: Session, body: dict) -> list[dict]:
        service_id = self._editable(session, body)
        items = strict_items((body or {}).get("contacts"), contact_item, contact_key, "Contacts")
        with ServiceContactM._meta.database.atomic():
            write_contacts(service_id, items)
        return contact_rows(service_id)

    def list_workgroups(self, session: Session, service: str) -> list[dict]:
        service_id = self._readable(session, service)
        return workgroup_rows(service_id) if service_id else []

    def replace_workgroups(self, session: Session, body: dict) -> list[dict]:
        service_id = self._editable(session, body)
        items = strict_items((body or {}).get("workgroups"), workgroup_item, workgroup_key, "Workgroups")
        with ServiceWorkgroupM._meta.database.atomic():
            write_workgroups(service_id, items)
        return workgroup_rows(service_id)

    def _readable(self, session: Session, service: str) -> int | None:
        session = self.get_user_action.run(session)
        self.check_permissions_uc.check_any(session, *CATALOG_READ_PERMISSIONS)
        name = _service_name(service)
        if name is None:
            return None
        found = ServiceM.select(ServiceM.id).where(ServiceM.name == name).first()
        return found.id if found else None

    def _editable(self, session: Session, body: dict) -> int:
        session = self.get_user_action.run(session)
        self.check_permissions_uc.check_permission(session, USER_PERMISSION_SERVICE_EDIT)
        name = _service_name((body or {}).get("name"))
        if name is None:
            raise CoreException(message="Service name is required")
        found = ServiceM.select(ServiceM.id).where(ServiceM.name == name).first()
        if not found:
            raise CoreException(message="Service not found", reason=_NOT_FOUND)
        return found.id
