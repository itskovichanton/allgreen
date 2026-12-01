import random
from datetime import datetime, timedelta, timezone
from typing import Protocol

from fastcore.parallel import threaded
from src.allgreen.jwt import JWT
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_core_itskovichanton.utils import repeat, to_dict_deep
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException, ERR_REASON_ACCESS_DENIED
from src.mybootstrap_pyauth_itskovichanton.backend.auth import Authentificator
from src.mybootstrap_pyauth_itskovichanton.backend.user_repo import UserRepo
from src.allgreen.apis.alerts.alerts import Alerts, Alert

from src.allgreen.adminapi.backend.entity.common import USER_PERMISSION_SERVICE_ADMINUI, QuickAccess
from src.allgreen.adminapi.backend.repo.quick_access import QuickAccessRepo
from src.allgreen.adminapi.backend.repo.user_permission import UserPermissionRepo


class QuickAccessUseCase(Protocol):

    def check_pin(self, username, pin) -> str:
        ...

    def validate_token(self, token):
        ...


class _Config:
    lifetime_hours: int = 30


def _raise_access_denied():
    raise CoreException(message="Access denied", reason=ERR_REASON_ACCESS_DENIED)


@bean(cfg=("quick_access", _Config, _Config()))
class QuickAccessUseCaseImpl(QuickAccessUseCase):
    qa_repo: QuickAccessRepo
    user_repo: UserRepo
    user_permission_repo: UserPermissionRepo
    jwt_generator: JWT
    auther: Authentificator
    logger_service: LoggerService
    alerts: Alerts

    def init(self):
        self._logger = self.logger_service.get_file_logger("pin")
        self._lifetime_hours_td = timedelta(hours=self.cfg.lifetime_hours)
        self._first_start = True
        # self._start_updating()

    def check_pin(self, username, pin) -> str:
        q = self.qa_repo.get_by_username(username)
        if not q or (q.pin != pin):
            _raise_access_denied()
        user_id = q.user.id
        if not self.user_permission_repo.has_permission(user_id, USER_PERMISSION_SERVICE_ADMINUI):
            _raise_access_denied()
        # Sign-in is the PIN. The account has no password column; the session
        # registrar still refuses an empty password, so fill it in memory only.
        if not getattr(q.user, "password", None):
            q.user.password = "pin"
        return self.jwt_generator.generate(
            expiration=datetime.now(timezone.utc) + self._lifetime_hours_td,
            claims={
                "username": q.user.username,
                "name": q.user.name,
                "role": q.user.role,
                "lang": q.user.lang,
                "permissions": self.user_permission_repo.names(user_id),
                "sessionToken": self.auther.register(q.user, idempotent=True).token,
            },
        )

    @threaded
    @repeat(interval=5 * 60)
    def _start_updating(self):
        now = datetime.now()
        for q in self.qa_repo.all():
            self._logger.info(to_dict_deep(q))
            if self._first_start or (not q.updated_at) or (self._expiration_time(q).replace(tzinfo=None) < now):
                q.updated_at = now
                q.pin = str(random.randint(1000, 100000))
                m = f"user={q.user}, pin={q.pin}"
                self.alerts.send(Alert(thread="", message=m, subject="pin",
                                       ttl_sec=30 * 60 * 60, recipients=[], key=m))
                self.qa_repo.update(q)
        if self._first_start:
            self._first_start = False

    def _expiration_time(self, q: QuickAccess):
        return q.updated_at + self._lifetime_hours_td

    def validate_token(self, token):
        try:
            data = self.jwt_generator.decode_jwt(token, verify_exp=True)
        except:
            _raise_access_denied()

        if not self.qa_repo.get_by_username(data.get("username")):
            _raise_access_denied()
