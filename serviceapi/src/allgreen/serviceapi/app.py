from dataclasses import dataclass

from src.mybootstrap_core_itskovichanton.app import Application
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_pyauth_itskovichanton.backend.auth import Authentificator
from src.mybootstrap_pyauth_itskovichanton.entities import User

from src.allgreen.serviceapi.backend.apis.error_hook import ErrHook
from src.allgreen.serviceapi.backend.repo.db import DB
from src.allgreen.serviceapi.backend.usecase.alerts import Alerts
from src.allgreen.serviceapi.backend.usecase.deploy_action_recorder import DeployActionRecorder
from src.allgreen.serviceapi.backend.usecase.deploy_reanimator import DeployReanimatorUseCase
from src.allgreen.serviceapi.backend.usecase.healthcheck import HealthcheckUseCase
from src.allgreen.serviceapi.backend.usecase.service_materials import ServiceMaterialsSyncImpl
from src.allgreen.serviceapi.frontend.server import Server


@dataclass
class _Auth:
    username: str = "serviceapi"
    password: str = ""


@bean(auth=("auth", _Auth, _Auth()))
class ServiceApiApp(Application):
    server: Server
    db: DB
    healthcheck: HealthcheckUseCase
    service_materials: ServiceMaterialsSyncImpl
    deploy_reanimator_uc: DeployReanimatorUseCase
    deploy_action_recorder: DeployActionRecorder
    alerts: Alerts
    auther: Authentificator
    err_hook: ErrHook
    logger_service: LoggerService

    def run(self):
        if self.auth.username and self.auth.password:
            self.auther.register(User(username=self.auth.username, password=self.auth.password), idempotent=True)
        self.server.start()
