"""Pull each service's allgreen/info card and files into Allgreen.

Every 20 minutes the walk takes a prod service that was never synced, copies its files into S3,
and posts the card to adminapi in soft mode. After that only the sync button on the service page
pulls it again, in soft or hard mode. Every walk also copies the machine team onto a service
whose own team is empty.
"""

import mimetypes
import re
import threading
from datetime import datetime
from typing import Protocol
from urllib.parse import quote

from fastcore.parallel import threaded
from src.allgreen.apis.common.hc.backend.hc import HealthCheckUsecase
from src.allgreen.object_storage import ObjectStorage, StoredObject
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_core_itskovichanton.utils import repeat, silent_catch
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException, \
    ERR_REASON_SERVER_RESPONDED_WITH_ERROR_NOT_FOUND

from src.allgreen.serviceapi.backend.apis.paas import PaaS
from src.allgreen.serviceapi.backend.entity.common import Deploy
from src.allgreen.serviceapi.backend.usecase.checklist_window import _Auth, check_s2s
from src.allgreen.serviceapi.backend.usecase.list_deploys import ListDeploysUseCase

_SYNC_INTERVAL_SEC = 1200
_PREFIX = "service-files"
_NOT_FOUND = ERR_REASON_SERVER_RESPONDED_WITH_ERROR_NOT_FOUND
_SHA256 = re.compile(r"^[0-9a-f]{64}$")

MODE_SOFT = "soft"
MODE_HARD = "hard"


class ServiceInfoSync(Protocol):

    def sync_once(self) -> None:
        """One walk over prod deploys. Info is pulled only when the card was never synced."""
        ...

    def sync_one(self, service: str, mode: str) -> dict:
        """Pull one service now, whether or not it was synced before."""
        ...

    def trigger(self, service: str, mode: str, authorization: str | None) -> dict:
        """sync_one for adminapi, behind the serviceapi Basic account."""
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


def parse_mode(value) -> str:
    mode = str(value or "").strip().lower()
    if mode not in (MODE_SOFT, MODE_HARD):
        raise CoreException(message="Sync mode is soft or hard")
    return mode


def encode_title(title) -> str:
    """S3 metadata is ASCII, so a title is stored percent-encoded."""
    text = str(title or "").strip()
    return quote(text, safe="") if text else ""


def machine_ip(deploy: Deploy) -> str:
    machine = getattr(deploy, "machine", None)
    if isinstance(machine, str):
        return machine.strip()
    return str(getattr(machine, "ip", None) or "").strip()


def is_prod_deploy(deploy: Deploy) -> bool:
    """A deploy with no environment stays with production, which is the default view."""
    env = (getattr(deploy, "env", None) or "").strip().lower()
    return env in ("", "prod")


def pick_deploys(deploys: list[Deploy]) -> dict[str, Deploy]:
    """One deploy per service name with a usable URL, a listening one when there is one."""
    chosen: dict[str, Deploy] = {}
    for deploy in deploys or []:
        name = _safe_service_name(deploy.name)
        if name is None or _base_url(deploy) is None:
            continue
        current = chosen.get(name)
        if current is None or (_listening(deploy) and not _listening(current)):
            chosen[name] = deploy
    return chosen


def remote_entries(payload) -> list[tuple[str, str | None, str | None]] | None:
    """(path, sha256, title) from a /allgreen/files or /paas/files body. Not that shape — None."""
    remote = payload.get("files") if isinstance(payload, dict) else None
    if not isinstance(remote, list):
        return None
    entries = []
    seen = set()
    for item in remote:
        rel = item.get("name") if isinstance(item, dict) else None
        if not isinstance(rel, str):
            continue
        rel = rel.strip().replace("\\", "/")
        if _escapes(rel) or rel in seen:
            continue
        seen.add(rel)
        sha = item.get("sha256")
        sha = sha.strip().lower() if isinstance(sha, str) and _SHA256.match(sha.strip().lower()) else None
        title = item.get("title")
        title = title.strip() if isinstance(title, str) and title.strip() else None
        entries.append((rel, sha, title))
    return entries


def needs_copy(current: StoredObject | None, sha: str | None, title: str | None) -> bool:
    """Download only when the stored copy is missing, its sha256 differs, or the title changed."""
    if current is None or sha is None:
        return True
    if current.metadata.get("sha256") != sha:
        return True
    return (current.metadata.get("title") or "") != encode_title(title)


def stale_keys(stored: list[StoredObject], kept: set[str]) -> list[str]:
    """Stored keys the service no longer publishes. Hard sync deletes them."""
    return [item.key for item in stored if item.key not in kept and not item.key.endswith("/")]


@bean(auth=("auth", _Auth, _Auth()))
class ServiceInfoSyncImpl(ServiceInfoSync):
    list_deploys_uc: ListDeploysUseCase
    storage: ObjectStorage
    paas: PaaS
    logger_service: LoggerService
    hc: HealthCheckUsecase

    def init(self, **kwargs):
        self._logger = self.logger_service.get_file_logger("service-info")
        self._session = self.logger_service.get_logged_session("service-info")
        self._session.timeout = 20
        self._lock = threading.Lock()
        self._last_ok = None
        self._last_error = None
        self.hc.get_health().add_check(self._check_sync)
        self._sync()

    def sync_once(self) -> None:
        self._walk()

    def trigger(self, service: str, mode: str, authorization: str | None) -> dict:
        check_s2s(self.auth, authorization)
        return self.sync_one(service, mode)

    def sync_one(self, service: str, mode: str) -> dict:
        name = _safe_service_name(service)
        if name is None:
            raise CoreException(message="Service name is required")
        mode = parse_mode(mode)
        deploy = self._deploy_for(name)
        with self._lock:
            return self._pull(name, deploy, mode)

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
            self._walk()
        except (Exception, CoreException) as ex:
            self._last_error = str(ex)
            self._logger.exception("service info sync failed")
            return
        self._last_ok = datetime.now().isoformat(timespec="seconds")
        self._last_error = None

    def _walk(self):
        # Machine.env is empty on some hosts, so list every checked machine and keep prod deploys.
        listing = self.list_deploys_uc.find(
            filter=Deploy(),
            with_machines=False,
            with_healthcheck=False,
        )
        deploys = [deploy for deploy in (listing.deploys if listing and listing.deploys else [])
                   if is_prod_deploy(deploy)]
        for name, deploy in pick_deploys(deploys).items():
            try:
                state = self.paas.service_sync_state(name)
                if not state.get("info_synced_at"):
                    try:
                        with self._lock:
                            self._pull(name, deploy, MODE_SOFT)
                    except (Exception, CoreException) as ex:
                        self._logger.info("service info for %s skipped: %s", name, ex)
                filled = self.paas.fill_empty_service_team(name, machine_ip(deploy))
                if filled.get("copied"):
                    self._logger.info("service team for %s copied from %s: %s",
                                      name, machine_ip(deploy), filled.get("copied"))
            except (Exception, CoreException) as ex:
                self._logger.info("service info for %s skipped: %s", name, ex)

    def _deploy_for(self, name: str) -> Deploy:
        listing = self.list_deploys_uc.find(
            filter=Deploy(name=name),
            with_machines=False,
            with_healthcheck=False,
        )
        deploys = [deploy for deploy in (listing.deploys if listing and listing.deploys else [])
                   if (deploy.name or "").strip() == name and _base_url(deploy)]
        if not deploys:
            raise CoreException(message=f"No deploy of {name} with an address to read allgreen/info from",
                                reason=_NOT_FOUND)

        def rank(deploy: Deploy):
            return (deploy.env or "").strip().lower() == "prod", _listening(deploy)

        return max(deploys, key=rank)

    def _pull(self, name: str, deploy: Deploy, mode: str) -> dict:
        base = _base_url(deploy)
        info = self._read_info(name, base)
        files = self._copy_files(name, base, mode)
        applied = self.paas.apply_service_info(name, mode, info, machine_ip(deploy))
        self._logger.info("service info for %s synced (%s): %s", name, mode, files)
        return {**applied, "files": files}

    def _read_info(self, name: str, base: str) -> dict:
        try:
            response = self._session.get(f"{base}/allgreen/info", timeout=20)
        except Exception as ex:
            raise CoreException(message=f"{name} did not answer /allgreen/info: {ex}") from ex
        if response.status_code == 404:
            raise CoreException(message=f"{name} does not publish allgreen/info.yml", reason=_NOT_FOUND)
        if response.status_code != 200:
            raise CoreException(message=f"{name}: /allgreen/info returned {response.status_code}")
        try:
            payload = response.json()
        except Exception as ex:
            raise CoreException(message=f"{name}: /allgreen/info is not JSON") from ex
        if not isinstance(payload, dict):
            raise CoreException(message=f"{name}: /allgreen/info is not a JSON object")
        return payload

    def _remote_files(self, base: str) -> tuple[list | None, str | None]:
        """The /allgreen/files listing, or /paas/files from a service on an older SDK."""
        for prefix in ("/allgreen/files", "/paas/files"):
            try:
                response = self._session.get(f"{base}{prefix}", timeout=20)
            except Exception:
                continue
            if response.status_code != 200:
                continue
            try:
                entries = remote_entries(response.json())
            except Exception:
                continue
            if entries is not None:
                return entries, prefix
        return None, None

    def _copy_files(self, name: str, base: str, mode: str) -> dict:
        summary = {"listed": False, "copied": 0, "unchanged": 0, "failed": 0, "removed": 0}
        entries, prefix = self._remote_files(base)
        if entries is None:
            self._logger.info("files of %s skipped: no file listing", name)
            return summary
        summary["listed"] = True
        kept: set[str] = set()
        for rel, sha, title in entries:
            key = _key(name, rel)
            kept.add(key)
            if not needs_copy(self.storage.head(key), sha, title):
                summary["unchanged"] += 1
                continue
            quoted = "/".join(quote(part) for part in rel.split("/"))
            try:
                file_response = self._session.get(f"{base}{prefix}/{quoted}", timeout=60)
            except Exception:
                summary["failed"] += 1
                continue
            if file_response.status_code != 200:
                self._logger.info("skipping file %s/%s: %s", name, rel, file_response.status_code)
                summary["failed"] += 1
                continue
            content_type = mimetypes.guess_type(rel)[0] or "application/octet-stream"
            meta = {}
            if sha:
                meta["sha256"] = sha
            if title:
                meta["title"] = encode_title(title)
            self.storage.put(key, file_response.content, content_type, meta)
            summary["copied"] += 1

        if mode == MODE_HARD:
            for key in stale_keys(self.storage.list(f"{_PREFIX}/{name}/"), kept):
                self.storage.delete(key)
                summary["removed"] += 1
        return summary
