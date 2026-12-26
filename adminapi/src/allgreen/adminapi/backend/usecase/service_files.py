"""Serve the service files that serviceapi copied into S3."""

from dataclasses import dataclass
from typing import Protocol
from urllib.parse import unquote

from src.allgreen.object_storage import ObjectStorage
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException, \
    ERR_REASON_SERVER_RESPONDED_WITH_ERROR_NOT_FOUND
from src.mybootstrap_pyauth_itskovichanton.entities import Session
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction

from src.allgreen.adminapi.backend.entity.common import CATALOG_READ_PERMISSIONS
from src.allgreen.adminapi.backend.usecase.check_account_permission import CheckAccountPermissionUseCase

_PREFIX = "service-files"
_NOT_FOUND = ERR_REASON_SERVER_RESPONDED_WITH_ERROR_NOT_FOUND


@dataclass
class StoredFile:
    data: bytes
    filename: str
    content_type: str


class ServiceFilesUseCase(Protocol):

    def list_files(self, session: Session, service: str) -> list[dict]:
        ...

    def download(self, session: Session, service: str, name: str) -> StoredFile:
        ...


def _safe_service_name(service: str) -> str | None:
    name = (service or "").strip()
    if not name or name in {".", ".."} or "/" in name or "\\" in name or "\x00" in name:
        return None
    return name


def _escapes(rel: str) -> bool:
    if not rel or rel.startswith("/"):
        return True
    return any(part in ("", ".", "..") for part in rel.split("/"))


def _key(service: str, rel: str) -> str:
    return f"{_PREFIX}/{service}/{rel}"


@bean
class ServiceFilesUseCaseImpl(ServiceFilesUseCase):

    storage: ObjectStorage
    check_permissions_uc: CheckAccountPermissionUseCase
    get_user_action: GetUserAction

    def list_files(self, session: Session, service: str) -> list[dict]:
        self._authorize(session)
        name = _safe_service_name(service)
        if name is None:
            raise CoreException(message="service not found", reason=_NOT_FOUND)
        prefix = f"{_PREFIX}/{name}/"
        files = []
        for item in self.storage.list(prefix):
            rel = item.key[len(prefix):]
            if not rel or rel.endswith("/") or _escapes(rel):
                continue
            row = {"name": rel, "size": item.size}
            title = self._title(item.key)
            if title:
                row["title"] = title
            files.append(row)
        files.sort(key=lambda row: row["name"])
        return files

    def download(self, session: Session, service: str, name: str) -> StoredFile:
        self._authorize(session)
        service_name = _safe_service_name(service)
        rel = (name or "").strip().replace("\\", "/")
        if service_name is None or _escapes(rel):
            raise CoreException(message="file not found", reason=_NOT_FOUND)
        try:
            data, content_type = self.storage.get(_key(service_name, rel))
        except CoreException as ex:
            raise CoreException(message="file not found", reason=_NOT_FOUND) from ex
        return StoredFile(data=data, filename=rel.split("/")[-1], content_type=content_type)

    def _title(self, key: str) -> str | None:
        """Title from allgreen/info.yml. S3 metadata is ASCII, so serviceapi stores it percent-encoded."""
        try:
            head = self.storage.head(key)
        except CoreException:
            return None
        raw = (head.metadata.get("title") if head else None) or ""
        return unquote(raw).strip() or None

    def _authorize(self, session: Session):
        session = self.get_user_action.run(session)
        self.check_permissions_uc.check_any(session, *CATALOG_READ_PERMISSIONS)
