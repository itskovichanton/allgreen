from dataclasses import dataclass
from typing import Protocol

from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_core_itskovichanton.utils import to_dict_deep
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_fastapi_itskovichanton.utils import parse_response
from src.mybootstrap_pyauth_itskovichanton.entities import AuthArgs

from src.allgreen.adminapi.backend.entity.common import Deploy, DeployListing, Machine


class ServiceApi(Protocol):

    def search_deploys(self, filter: Deploy, with_healthcheck=False, with_machines=False, with_syslog_problems=False) -> DeployListing:
        ...

    def execute_action_on_deploy(self, deploy: Deploy | str, action: str, machine: Machine | str):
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
        return parse_response(self._session.post(url=self._get_endpoint_url("deploy/list"),
                                                 json={
                                                     "with_syslog_problems": with_syslog_problems,
                                                     "with_healthcheck": with_healthcheck,
                                                     "with_machines": with_machines,
                                                     "filter": to_dict_deep(filter) or {},
                                                 }),
                              cl=DeployListing)

    def execute_action_on_deploy(self, deploy: Deploy | str, action: str, machine: Machine | str):
        return parse_response(self._session.get(url=self._get_endpoint_url(f"deploy/{action}"),
                                                params={
                                                    "deploy_name": deploy.systemd_name,
                                                    "machine": machine,
                                                    "action": action,
                                                },
                                                timeout=120))

    def _get_endpoint_url(self, endpoint):
        return f"{self.config.url}/{endpoint}"
