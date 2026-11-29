"""Вход по логину/паролю."""

from dataclasses import dataclass
from typing import Protocol

from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException, ERR_REASON_ACCESS_DENIED, ERR_REASON_VALIDATION
from src.mybootstrap_pyauth_itskovichanton.backend.user_repo import UserRepo
from src.mybootstrap_pyauth_itskovichanton.entities import User as Account

from src.allgreen.adminui.infra.password import Md5PasswordValidator


@dataclass
class LoginRequest:
    username: str
    password: str


class LoginUseCase(Protocol):
    def execute(self, req: LoginRequest) -> Account:
        ...


@bean
class LoginUseCaseImpl(LoginUseCase):
    user_repo: UserRepo
    password_validator: Md5PasswordValidator

    def execute(self, req: LoginRequest) -> Account:
        username = (req.username or "").strip()
        password = req.password or ""
        if not username or not password:
            raise CoreException(message="Укажите логин и пароль", reason=ERR_REASON_VALIDATION)

        account = self.user_repo.find(Account(username=username))
        if account is None:
            raise CoreException(message=f"Пользователь {username} не найден", reason=ERR_REASON_ACCESS_DENIED)

        if not self.password_validator.password_are_matched(password, account.password):
            raise CoreException(message="Неверный пароль", reason=ERR_REASON_ACCESS_DENIED)

        account.password = None
        return account
