from dataclasses import dataclass
from typing import Protocol

from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_core_itskovichanton.utils import to_dict_deep
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_fastapi_itskovichanton.utils import parse_response
from src.mybootstrap_pyauth_itskovichanton.entities import AuthArgs

from src.allgreen.alerts.entities.common import DeployListing, Deploy


@dataclass
class _Config:
    url: str = ""
    s2s: AuthArgs = None


class PaaS(Protocol):

    def find_deploys(self, filter: Deploy, with_healthcheck=False, with_machines=False,
                     with_syslog_problems=False) -> DeployListing:
        ...

    def execute_deploy_action(self, action, machine, deploy_name, actor: str = None, reason: str = None):
        ...


@bean(config=("paas", _Config, _Config()))
class PaaSImpl(PaaS):
    logger_service: LoggerService

    def init(self, **kwargs):
        self._session = self.logger_service.get_logged_session("paas")
        if self.config.s2s:
            self._session.auth = (self.config.s2s.username, self.config.s2s.password)
        self._session.timeout = 5

    def find_deploys(self, filter: Deploy, with_healthcheck=False, with_machines=False,
                     with_syslog_problems=False) -> DeployListing:
        return parse_response(
            cl=DeployListing,
            r=self._session.post(timeout=300, url=f"{self.config.url}/deploy/list",
                                 json={"with_healthcheck": with_healthcheck,
                                       "with_machines": with_machines,
                                       "with_syslog_problems": with_syslog_problems,
                                       "filter": to_dict_deep(filter)}),
        )

    def execute_deploy_action(self, action, machine, deploy_name, actor: str = None, reason: str = None):
        params = {"deploy_name": deploy_name, "machine": machine}
        if actor:
            params["actor"] = actor
        if reason:
            params["reason"] = reason
        return parse_response(self._session.get(timeout=300, url=f"{self.config.url}/deploy/{action}",
                                                params=params),
                              )
