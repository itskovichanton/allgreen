from dataclasses import dataclass

from src.mybootstrap_core_itskovichanton.app import Application
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_pyauth_itskovichanton.backend.auth import Authentificator
from src.mybootstrap_pyauth_itskovichanton.entities import User

from src.allgreen.adminapi.backend.repo.db import DB
from src.allgreen.adminapi.backend.repo.user import DBUserRepoImpl
from src.allgreen.adminapi.frontend.server import Server


@dataclass
class _Auth:
    username: str = "adminapi"
    password: str = ""


@bean(auth=("auth", _Auth, _Auth()))
class AdminApiApp(Application):
    server: Server
    db: DB
    user_repo: DBUserRepoImpl
    auther: Authentificator
    logger_service: LoggerService

    def run(self):
        self.auther.user_repo = self.user_repo
        if self.auth.username and self.auth.password:
            self.auther.register(User(username=self.auth.username, password=self.auth.password), idempotent=True)
        self.server.start()
