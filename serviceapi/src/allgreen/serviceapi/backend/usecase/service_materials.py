"""Pull materials/paas from prod deploys and store the bytes in S3."""

from datetime import datetime
from typing import Protocol
from urllib.parse import quote
import mimetypes

from fastcore.parallel import threaded
from src.allgreen.apis.common.hc.backend.hc import HealthCheckUsecase
from src.allgreen.object_storage import ObjectStorage
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_core_itskovichanton.utils import repeat, silent_catch
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException

from src.allgreen.serviceapi.backend.entity.common import Deploy
from src.allgreen.serviceapi.backend.usecase.list_deploys import ListDeploysUseCase

_SYNC_INTERVAL_SEC = 60
_PREFIX = "service-files"


class ServiceMaterialsSync(Protocol):

    def sync_once(self) -> None:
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


def _key(service: str, rel: str) -> str:
    return f"{_PREFIX}/{service}/{rel}"


@bean
class ServiceMaterialsSyncImpl(ServiceMaterialsSync):
    """About once a minute, copy each prod service's /paas/files into the bucket."""

    list_deploys_uc: ListDeploysUseCase
    storage: ObjectStorage
    logger_service: LoggerService
    hc: HealthCheckUsecase

    def init(self):
        self._logger = self.logger_service.get_file_logger("service-files")
        self._session = self.logger_service.get_logged_session("service-files")
        self._session.timeout = 20
        self._last_ok = None
        self._last_error = None
        self.hc.get_health().add_check(self._check_sync)
        self._sync()

    def sync_once(self) -> None:
        self._sync_once()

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
        listing = self.list_deploys_uc.find(
            filter=Deploy(env="prod"),
            with_machines=False,
            with_healthcheck=False,
        )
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

        prefix = f"{_PREFIX}/{name}/"
        kept: set[str] = set()
        for item in remote:
            rel = item.get("name") if isinstance(item, dict) else None
            if not isinstance(rel, str):
                continue
            rel = rel.strip().replace("\\", "/")
            if _escapes(rel):
                continue
            key = _key(name, rel)
            kept.add(key)
            remote_sha = item.get("sha256")
            if isinstance(remote_sha, str):
                current = self.storage.head(key)
                if current is not None and current.metadata.get("sha256") == remote_sha.strip().lower():
                    continue
            quoted = "/".join(quote(part) for part in rel.split("/"))
            file_response = self._session.get(f"{base}/paas/files/{quoted}", timeout=60)
            if file_response.status_code != 200:
                self._logger.info("skipping file %s/%s: %s", name, rel, file_response.status_code)
                continue
            content_type = mimetypes.guess_type(rel)[0] or "application/octet-stream"
            meta = {}
            if isinstance(remote_sha, str) and len(remote_sha.strip()) == 64:
                meta["sha256"] = remote_sha.strip().lower()
            self.storage.put(key, file_response.content, content_type, meta)

        for stored in self.storage.list(prefix):
            if stored.key not in kept and not stored.key.endswith("/"):
                self.storage.delete(stored.key)
