"""Named http(s) links stored on a catalog service."""

from typing import Protocol
from urllib.parse import urlparse

from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException, \
    ERR_REASON_SERVER_RESPONDED_WITH_ERROR_NOT_FOUND
from src.mybootstrap_pyauth_itskovichanton.entities import Session
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction

from src.allgreen.adminapi.backend.entity.common import CATALOG_READ_PERMISSIONS, USER_PERMISSION_SERVICE_EDIT
from src.allgreen.adminapi.backend.repo.schema import ServiceLinkM, ServiceM
from src.allgreen.adminapi.backend.usecase.check_account_permission import CheckAccountPermissionUseCase

_TITLE_MAX = 200
_URL_MAX = 2000
_LINKS_MAX = 40
_NOT_FOUND = ERR_REASON_SERVER_RESPONDED_WITH_ERROR_NOT_FOUND


class ServiceLinksUseCase(Protocol):

    def list_links(self, session: Session, service: str) -> list[dict]:
        ...

    def replace(self, session: Session, body: dict) -> list[dict]:
        ...


def _service_name(value) -> str | None:
    name = str(value or "").strip()
    if not name or len(name) > 120 or name in {".", ".."} or "/" in name or "\\" in name or "\x00" in name:
        return None
    return name


def _rows(service_id: int) -> list[dict]:
    query = (ServiceLinkM
             .select()
             .where(ServiceLinkM.service == service_id)
             .order_by(ServiceLinkM.position, ServiceLinkM.id))
    return [{"title": row.title, "url": row.url} for row in query]


def _link(item) -> tuple[str, str]:
    if not isinstance(item, dict):
        raise CoreException(message="Each link needs a title and a URL")
    title = str(item.get("title") or "").replace("\r\n", " ").strip()
    url = str(item.get("url") or "").strip()
    if not title or not url:
        raise CoreException(message="Each link needs a title and a URL")
    if len(title) > _TITLE_MAX:
        raise CoreException(message=f"A link title is at most {_TITLE_MAX} characters")
    if len(url) > _URL_MAX:
        raise CoreException(message=f"A link URL is at most {_URL_MAX} characters")
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise CoreException(message="A link URL must start with http:// or https://")
    return title, url


@bean
class ServiceLinksUseCaseImpl(ServiceLinksUseCase):
    check_permissions_uc: CheckAccountPermissionUseCase
    get_user_action: GetUserAction

    def list_links(self, session: Session, service: str) -> list[dict]:
        session = self.get_user_action.run(session)
        self.check_permissions_uc.check_any(session, *CATALOG_READ_PERMISSIONS)
        name = _service_name(service)
        if name is None:
            return []
        found = ServiceM.select(ServiceM.id).where(ServiceM.name == name).first()
        if not found:
            return []
        return _rows(found.id)

    def replace(self, session: Session, body: dict) -> list[dict]:
        session = self.get_user_action.run(session)
        self.check_permissions_uc.check_permission(session, USER_PERMISSION_SERVICE_EDIT)
        name = _service_name((body or {}).get("name"))
        if name is None:
            raise CoreException(message="Service name is required")
        found = ServiceM.select(ServiceM.id).where(ServiceM.name == name).first()
        if not found:
            raise CoreException(message="Service not found", reason=_NOT_FOUND)
        raw = (body or {}).get("links")
        if raw is None:
            raw = []
        if not isinstance(raw, list):
            raise CoreException(message="Links must be a list")
        if len(raw) > _LINKS_MAX:
            raise CoreException(message=f"A service can have at most {_LINKS_MAX} links")
        links = [_link(item) for item in raw]
        with ServiceLinkM._meta.database.atomic():
            ServiceLinkM.delete().where(ServiceLinkM.service == found.id).execute()
            for position, (title, url) in enumerate(links):
                ServiceLinkM.create(service=found.id, title=title, url=url, position=position)
        return _rows(found.id)
