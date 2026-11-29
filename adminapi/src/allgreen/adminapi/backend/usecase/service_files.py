"""materials/paas copies: collect from prod deploys and serve to the frontend."""

import hashlib
from datetime import datetime
from pathlib import Path
from typing import Protocol
from urllib.parse import quote

from fastcore.parallel import threaded
from src.allgreen.apis.common.hc.backend.hc import HealthCheckUsecase
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_core_itskovichanton.utils import repeat, silent_catch
from src.mybootstrap_ioc_itskovichanton.config import ConfigService
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException, \
    ERR_REASON_SERVER_RESPONDED_WITH_ERROR_NOT_FOUND
from src.mybootstrap_pyauth_itskovichanton.entities import Session
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction

from src.allgreen.adminapi.backend.apis.service_api import ServiceApi
from src.allgreen.adminapi.backend.entity.common import USER_PERMISSION_READ_DEPLOYS, Deploy
from src.allgreen.adminapi.backend.usecase.check_account_permission import CheckAccountPermissionUseCase

_SYNC_INTERVAL_SEC = 20 * 60
_NOT_FOUND = ERR_REASON_SERVER_RESPONDED_WITH_ERROR_NOT_FOUND


class ServiceFilesUseCase(Protocol):

    def list_files(self, session: Session, service: str) -> list[dict]:
        ...

    def file_path(self, session: Session, service: str, name: str) -> str:
        ...


def _listening(deploy: Deploy) -> bool:
    return (deploy.port_status or "").strip().upper() in ("LISTEN", "LISTENING")


def _base_url(deploy: Deploy) -> str | None:
    url = (deploy.internal_url or "").strip().rstrip("/")
    if not url.startswith(("http://", "https://")) or "<" in url:
        return None
    return url


def _safe_service_name(service: str) -> str | None:
    name = (service or "").strip()
    if not name or name in {".", ".."} or "/" in name or "\\" in name or "\x00" in name:
        return None
    return name


def _escapes(rel: str) -> bool:
    if not rel or rel.startswith("/"):
        return True
    return any(part in ("", ".", "..") for part in rel.split("/"))


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _same_sha256(path: Path, remote_sha: object) -> bool:
    """Local file already matches sha256 from the service file list."""
    if not isinstance(remote_sha, str) or not path.is_file():
        return False
    digest = remote_sha.strip().lower()
    if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
        return False
    return _file_sha256(path) == digest


@bean
class ServiceFilesUseCaseImpl(ServiceFilesUseCase):
    """Every 20 minutes pulls /paas/files from prod deploys into service-files."""

    service_api: ServiceApi
    config_service: ConfigService
    logger_service: LoggerService
    hc: HealthCheckUsecase
    check_permissions_uc: CheckAccountPermissionUseCase
    get_user_action: GetUserAction

    def init(self):
        self._logger = self.logger_service.get_file_logger("service-files")
        self._session = self.logger_service.get_logged_session("service-files")
        self._session.timeout = 20
        self._last_ok = None
        self._last_error = None
        self.hc.get_health().add_check(self._check_sync)
        self._sync()

    def list_files(self, session: Session, service: str) -> list[dict]:
        self._authorize(session)
        dest = self._service_dir(service)
        if dest is None:
            raise CoreException(message="service not found", reason=_NOT_FOUND)
        if not dest.is_dir():
            return []
        files = []
        for path in dest.rglob("*"):
            if not path.is_file() or path.name.endswith(".part"):
                continue
            files.append({"name": path.relative_to(dest).as_posix(), "size": path.stat().st_size})
        files.sort(key=lambda item: item["name"])
        return files

    def file_path(self, session: Session, service: str, name: str) -> str:
        self._authorize(session)
        target = self._resolve(service, name)
        if target is None or not target.is_file():
            raise CoreException(message="file not found", reason=_NOT_FOUND)
        return str(target)

    def _authorize(self, session: Session):
        session = self.get_user_action.run(session)
        self.check_permissions_uc.check_permission(session, USER_PERMISSION_READ_DEPLOYS)

    def _check_sync(self):
        if self._last_error and not self._last_ok:
            return False, self._last_error
        ok = self._last_ok or "never yet"
        err = self._last_error or "none"
        return True, f"last successful run: {ok}; error: {err}"

    @threaded
    @repeat(interval=_SYNC_INTERVAL_SEC)
    @silent_catch
    def _sync(self):
        try:
            self._sync_once()
        except (Exception, CoreException) as ex:
            self._last_error = str(ex)
            self._logger.exception("service file sync failed")
            return
        self._last_ok = datetime.now().isoformat(timespec="seconds")
        self._last_error = None

    def _sync_once(self):
        listing = self.service_api.search_deploys(Deploy(env="prod"))
        deploys = listing.deploys if listing and listing.deploys else []
        chosen: dict[str, Deploy] = {}
        for deploy in deploys:
            name = _safe_service_name(deploy.name)
            if name is None or _base_url(deploy) is None:
                continue
            current = chosen.get(name)
            if current is None or (_listening(deploy) and not _listening(current)):
                chosen[name] = deploy
        for name, deploy in chosen.items():
            try:
                self._pull(name, deploy)
            except (Exception, CoreException):
                self._logger.exception("service files for %s skipped", name)

    def _pull(self, name: str, deploy: Deploy):
        base = _base_url(deploy)
        response = self._session.get(f"{base}/paas/files", timeout=20)
        if response.status_code != 200:
            self._logger.info("skipping %s: /paas/files returned %s", name, response.status_code)
            return
        try:
            payload = response.json()
        except Exception:
            self._logger.info("skipping %s: /paas/files response is not json", name)
            return
        remote = payload.get("files") if isinstance(payload, dict) else None
        if not isinstance(remote, list):
            self._logger.info("skipping %s: no files list", name)
            return

        dest = self._service_dir(name)
        if dest is None:
            return
        if not remote and not dest.is_dir():
            return
        dest.mkdir(parents=True, exist_ok=True)
        kept: set[Path] = set()
        for item in remote:
            rel = item.get("name") if isinstance(item, dict) else None
            if not isinstance(rel, str):
                continue
            target = self._resolve(name, rel)
            if target is None:
                continue
            kept.add(target)
            try:
                if _same_sha256(target, item.get("sha256")):
                    continue
                quoted = "/".join(quote(part) for part in rel.split("/"))
                file_response = self._session.get(f"{base}/paas/files/{quoted}", timeout=60)
                if file_response.status_code != 200:
                    self._logger.info("skipping file %s/%s: %s", name, rel, file_response.status_code)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                tmp = target.with_name(target.name + ".part")
                tmp.write_bytes(file_response.content)
                tmp.replace(target)
            except (Exception, CoreException):
                self._logger.exception("file %s/%s skipped", name, rel)

        for path in list(dest.rglob("*")):
            if path.is_file() and path.resolve() not in kept:
                path.unlink(missing_ok=True)
        for directory in sorted((p for p in dest.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
            try:
                directory.rmdir()
            except OSError:
                pass

    def _service_dir(self, service: str) -> Path | None:
        name = _safe_service_name(service)
        if name is None:
            return None
        root = Path(self.config_service.dir("service-files")).resolve()
        dest = (root / name).resolve()
        if not dest.is_relative_to(root):
            return None
        return dest

    def _resolve(self, service: str, name: str) -> Path | None:
        dest = self._service_dir(service)
        if dest is None:
            return None
        rel = (name or "").strip().replace("\\", "/")
        if _escapes(rel):
            return None
        target = (dest / rel).resolve()
        try:
            target.relative_to(dest)
        except ValueError:
            return None
        return target
