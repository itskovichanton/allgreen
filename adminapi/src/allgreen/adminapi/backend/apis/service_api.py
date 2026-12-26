from dataclasses import dataclass
from typing import Protocol
from urllib.parse import quote

from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_core_itskovichanton.utils import to_dict_deep
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_fastapi_itskovichanton.utils import parse_response
from src.mybootstrap_pyauth_itskovichanton.entities import AuthArgs

from src.allgreen.adminapi.backend.entity.common import Deploy, DeployListing, Machine


class ServiceApi(Protocol):

    def search_deploys(self, filter: Deploy, with_healthcheck=False, with_machines=False, with_syslog_problems=False) -> DeployListing:
        ...

    def execute_action_on_deploy(self, deploy: Deploy | str, action: str, machine: Machine | str,
                                 actor: str = None, reason: str = None):
        ...

    def machine_status(self, ip: str = None) -> list:
        ...

    def reboot_machine(self, ip: str):
        ...

    def health_settings(self) -> dict:
        ...

    def apply_health_settings(self, body: dict) -> dict:
        ...

    def service_health_settings(self, service: str) -> dict:
        ...

    def apply_service_health_settings(self, service: str, body: dict) -> dict:
        ...

    def set_service_healthcheck(self, service: str, enabled: bool) -> dict:
        ...

    def service_machines(self, service: str) -> list:
        ...

    def checklist_window(self, started_at: str) -> dict:
        ...

    def health_window(self, started_at: str) -> dict:
        ...

    def sync_service_info(self, service: str, mode: str) -> dict:
        """serviceapi pulls allgreen/info and the files from the deploy, then posts the card to /service/info-apply."""
        ...


@dataclass
class _Config:
    url: str = None
    s2s: AuthArgs = None


@bean(config=("serviceapi", _Config, _Config()))
class ServiceApiImpl(ServiceApi):
    logger_service: LoggerService

    def init(self, **kwargs):
        self._session = self.logger_service.get_logged_session("serviceapi")
        if self.config.s2s:
            self._session.auth = (self.config.s2s.username, self.config.s2s.password)
        self._session.timeout = 5

    def search_deploys(self, filter: Deploy, with_healthcheck=False, with_machines=False,
                       with_syslog_problems=False) -> DeployListing:
        # Deploy list probes every machine agent; unreachable hosts make this slow.
        return parse_response(self._session.post(url=self._get_endpoint_url("deploy/list"),
                                                 json={
                                                     "with_syslog_problems": with_syslog_problems,
                                                     "with_healthcheck": with_healthcheck,
                                                     "with_machines": with_machines,
                                                     "filter": to_dict_deep(filter) or {},
                                                 },
                                                 timeout=120),
                              cl=DeployListing)

    def execute_action_on_deploy(self, deploy: Deploy | str, action: str, machine: Machine | str,
                                 actor: str = None, reason: str = None):
        params = {
            "deploy_name": deploy.systemd_name,
            "machine": machine,
            "action": action,
        }
        if actor:
            params["actor"] = actor
        if reason:
            params["reason"] = reason
        return parse_response(self._session.get(url=self._get_endpoint_url(f"deploy/{action}"),
                                                params=params,
                                                timeout=120))

    def machine_status(self, ip: str = None) -> list:
        params = {"ip": ip} if ip else None
        result = parse_response(self._session.get(url=self._get_endpoint_url("machine/status"),
                                                   params=params,
                                                   timeout=20))
        return result or []

    def reboot_machine(self, ip: str):
        return parse_response(self._session.post(url=self._get_endpoint_url("machine/reboot"),
                                                  params={"ip": ip},
                                                  timeout=20))

    def health_settings(self) -> dict:
        return parse_response(self._session.get(url=self._get_endpoint_url("healthcheck/settings"), timeout=10)) or {}

    def apply_health_settings(self, body: dict) -> dict:
        return parse_response(self._session.post(url=self._get_endpoint_url("healthcheck/settings"),
                                                  json=body or {},
                                                  timeout=15))

    def service_health_settings(self, service: str) -> dict:
        return parse_response(self._session.get(
            url=self._get_endpoint_url(f"healthcheck/settings/{quote(service, safe='')}"), timeout=10)) or {}

    def apply_service_health_settings(self, service: str, body: dict) -> dict:
        return parse_response(self._session.post(
            url=self._get_endpoint_url(f"healthcheck/settings/{quote(service, safe='')}"),
            json=body or {},
            timeout=15))

    def set_service_healthcheck(self, service: str, enabled: bool) -> dict:
        return parse_response(self._session.post(
            url=self._get_endpoint_url("healthcheck/enabled"),
            json={"service": service, "enabled": bool(enabled)},
            timeout=15)) or {}

    def service_machines(self, service: str) -> list:
        result = parse_response(self._session.get(
            url=self._get_endpoint_url("healthcheck/machines"),
            params={"service": service},
            timeout=10,
        ))
        return result if isinstance(result, list) else []

    def checklist_window(self, started_at: str) -> dict:
        result = parse_response(self._session.get(
            url=self._get_endpoint_url("internal/checklist-window"),
            params={"started_at": started_at},
            timeout=120,
        ))
        return result if isinstance(result, dict) else {}

    def health_window(self, started_at: str) -> dict:
        result = parse_response(self._session.get(
            url=self._get_endpoint_url("internal/health-window"),
            params={"started_at": started_at},
            timeout=120,
        ))
        return result if isinstance(result, dict) else {}

    def sync_service_info(self, service: str, mode: str) -> dict:
        # Files are downloaded inside this call, so it can take minutes.
        # A separate session keeps this wait off the shared serviceapi lock.
        # Apply calls back into adminapi and itself lists deploys; that list
        # must not queue behind the sync that is waiting for apply.
        session = self.logger_service.get_logged_session("serviceapi-sync")
        if self.config.s2s:
            session.auth = (self.config.s2s.username, self.config.s2s.password)
        result = parse_response(session.post(
            url=self._get_endpoint_url("internal/service-info-sync"),
            json={"service": service, "mode": mode},
            timeout=600,
        ))
        return result if isinstance(result, dict) else {}

    def _get_endpoint_url(self, endpoint):
        return f"{self.config.url}/{endpoint}"
