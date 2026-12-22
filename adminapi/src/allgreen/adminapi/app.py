from dataclasses import dataclass

from src.mybootstrap_core_itskovichanton.app import Application
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_pyauth_itskovichanton.backend.auth import Authentificator, PasswordValidator
from src.mybootstrap_pyauth_itskovichanton.entities import User

from src.allgreen.adminapi.backend.entity.common import (
    USER_PERMISSION_ASSIGN_MACHINE_DUTY,
    USER_PERMISSION_ASSIGN_SERVICE_DUTY,
    USER_PERMISSION_OPERATE_DEPLOYS,
    USER_PERMISSION_SERVICE_ACTIONS,
    USER_PERMISSION_TAKE_MACHINE_DUTY,
    USER_PERMISSION_TAKE_SERVICE_DUTY,
)
from src.allgreen.adminapi.backend.repo.db import DB
from src.allgreen.adminapi.backend.repo.schema import DictUserPermissionM, UserM, UserPermissionM
from src.allgreen.adminapi.backend.repo.user import DBUserRepoImpl
from src.allgreen.adminapi.backend.usecase.daily_report import DailyReportScheduler
from src.allgreen.adminapi.frontend.server import Server
from src.allgreen.greeny import DEFAULT_GREENY_PASSWORD, GREENY_NAME, GREENY_ROLE, GREENY_USERNAME


@dataclass
class _Auth:
    username: str = "adminapi"
    password: str = ""


@bean(auth=("auth", _Auth, _Auth()), greeny_password=("greeny.password", str, DEFAULT_GREENY_PASSWORD))
class AdminApiApp(Application):
    server: Server
    db: DB
    user_repo: DBUserRepoImpl
    auther: Authentificator
    password_validator: PasswordValidator
    logger_service: LoggerService
    report_scheduler: DailyReportScheduler

    def run(self):
        self.auther.user_repo = self.user_repo
        if self.auth.username and self.auth.password:
            # The checker compares Argon2 hashes. A plaintext secret makes every
            # later login fail once the startup session expires.
            secret = self.password_validator.generate_hash(self.auth.password)
            self.auther.register(User(username=self.auth.username, password=secret), idempotent=True)
        self._ensure_greeny()
        self._ensure_duty_permissions()
        self.report_scheduler.start()
        self.server.start()

    def _ensure_duty_permissions(self):
        admin = UserM.get_or_none((UserM.username == "admin") & UserM.deleted_at.is_null())
        names = (
            USER_PERMISSION_TAKE_MACHINE_DUTY,
            USER_PERMISSION_ASSIGN_MACHINE_DUTY,
            USER_PERMISSION_TAKE_SERVICE_DUTY,
            USER_PERMISSION_ASSIGN_SERVICE_DUTY,
        )
        perms = {}
        for name in names:
            perms[name], _created = DictUserPermissionM.get_or_create(name=name)
        if admin is not None:
            for perm in perms.values():
                exists = UserPermissionM.select().where(
                    (UserPermissionM.user_id == admin.id) & (UserPermissionM.permission_id == perm.id)
                ).first()
                if exists is None:
                    UserPermissionM.insert(user_id=admin.id, permission_id=perm.id).execute()
        copies = (
            (USER_PERMISSION_TAKE_MACHINE_DUTY, USER_PERMISSION_TAKE_SERVICE_DUTY),
            (USER_PERMISSION_ASSIGN_MACHINE_DUTY, USER_PERMISSION_ASSIGN_SERVICE_DUTY),
        )
        for old_name, new_name in copies:
            holders = UserPermissionM.select().where(UserPermissionM.permission_id == perms[old_name].id)
            for row in holders:
                exists = UserPermissionM.select().where(
                    (UserPermissionM.user_id == row.user_id) & (UserPermissionM.permission_id == perms[new_name].id)
                ).first()
                if exists is None:
                    UserPermissionM.insert(user_id=row.user_id, permission_id=perms[new_name].id).execute()

    def _ensure_greeny(self):
        """Строка в списке пользователей и права на стоп/рестарт. Пароль живёт рядом, в карточке его нет."""
        row = UserM.get_or_none(UserM.username == GREENY_USERNAME)
        if row is None:
            row = UserM.create(
                username=GREENY_USERNAME,
                name=GREENY_NAME,
                email="greeny@allgreen.local",
                role=GREENY_ROLE,
                telegram_username=GREENY_USERNAME,
                status=1,
            )
        elif row.deleted_at is not None:
            row.deleted_at = None
            row.role = GREENY_ROLE
            row.save()
        for name in (USER_PERMISSION_SERVICE_ACTIONS, USER_PERMISSION_OPERATE_DEPLOYS):
            perm = DictUserPermissionM.get_or_none(DictUserPermissionM.name == name)
            if perm is None:
                continue
            exists = UserPermissionM.select().where(
                (UserPermissionM.user_id == row.id) & (UserPermissionM.permission_id == perm.id)
            ).first()
            if exists is None:
                UserPermissionM.insert(user_id=row.id, permission_id=perm.id).execute()
        secret = self.password_validator.generate_hash(self.greeny_password or DEFAULT_GREENY_PASSWORD)
        self.user_repo.put(User(
            username=GREENY_USERNAME,
            name=GREENY_NAME,
            role=GREENY_ROLE,
            password=secret,
            slug="service",
        ))
