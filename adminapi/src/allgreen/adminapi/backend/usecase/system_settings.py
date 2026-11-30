import smtplib
from email.message import EmailMessage
from typing import Protocol
from urllib.parse import quote

from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException
from src.mybootstrap_pyauth_itskovichanton.entities import Session
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction

from src.allgreen.adminapi.backend.entity.common import USER_PERMISSION_USER_CU
from src.allgreen.adminapi.backend.repo.schema import SystemSettingM
from src.allgreen.adminapi.backend.repo.user import DBUserRepo
from src.allgreen.adminapi.backend.usecase.check_account_permission import CheckAccountPermissionUseCase

_TELEGRAM_TOKEN = "telegram.token"
_TELEGRAM_CHAT = "telegram.chat_id"
_SMTP_HOST = "smtp.host"
_SMTP_PORT = "smtp.port"
_SMTP_USER = "smtp.username"
_SMTP_PASSWORD = "smtp.password"
_SMTP_FROM = "smtp.from"
_SMTP_TLS = "smtp.tls"


class SystemSettingsUseCase(Protocol):

    def get_telegram(self, session: Session) -> dict:
        ...

    def save_telegram(self, session: Session, body: dict) -> dict:
        ...

    def get_mail(self, session: Session) -> dict:
        ...

    def save_mail(self, session: Session, body: dict) -> dict:
        ...

    def send_test_mail(self, session: Session, to: str) -> dict:
        ...

    def runtime(self, session: Session) -> dict:
        ...


def _get(key: str) -> str:
    row = SystemSettingM.select().where(SystemSettingM.key == key).first()
    return "" if row is None or row.value is None else str(row.value)


def _put(key: str, value: str):
    row = SystemSettingM.get_or_none(SystemSettingM.key == key)
    if row is None:
        SystemSettingM.create(key=key, value=value)
        return
    row.value = value
    row.save()


def _clean(value) -> str:
    return str(value or "").strip()


def _smtp() -> dict:
    tls = _get(_SMTP_TLS)
    return {
        "host": _get(_SMTP_HOST),
        "port": int(_get(_SMTP_PORT) or "587"),
        "username": _get(_SMTP_USER),
        "password": _get(_SMTP_PASSWORD),
        "from": _get(_SMTP_FROM),
        "tls": tls != "false",
    }


def glitchtip_email_url(mail: dict | None = None) -> str:
    mail = mail or _smtp()
    host = _clean(mail.get("host"))
    if not host:
        return "consolemail://"
    user = quote(_clean(mail.get("username")), safe="")
    password = quote(_clean(mail.get("password")), safe="")
    auth = f"{user}:{password}@" if user or password else ""
    scheme = "smtp+tls" if mail.get("tls", True) else "smtp"
    port = int(mail.get("port") or 587)
    return f"{scheme}://{auth}{host}:{port}"


def send_mail(to: str, subject: str, body: str):
    mail = _smtp()
    if not mail["host"] or not mail["from"]:
        raise CoreException(message="SMTP host and From address are required")
    if not _clean(to):
        raise CoreException(message="Recipient is required")
    message = EmailMessage()
    message["From"] = mail["from"]
    message["To"] = to.strip()
    message["Subject"] = subject
    message.set_content(body)
    if mail["tls"]:
        with smtplib.SMTP(mail["host"], mail["port"], timeout=20) as client:
            client.starttls()
            if mail["username"]:
                client.login(mail["username"], mail["password"])
            client.send_message(message)
        return
    with smtplib.SMTP(mail["host"], mail["port"], timeout=20) as client:
        if mail["username"]:
            client.login(mail["username"], mail["password"])
        client.send_message(message)


def _public_mail() -> dict:
    mail = _smtp()
    return {
        "host": mail["host"],
        "port": mail["port"],
        "username": mail["username"],
        "from": mail["from"],
        "tls": mail["tls"],
        "password_set": bool(mail["password"]),
        "glitchtip_email_url": glitchtip_email_url(mail),
    }


def _public_telegram() -> dict:
    token = _get(_TELEGRAM_TOKEN)
    return {
        "token_set": bool(token),
        "token_hint": token[-4:] if len(token) >= 4 else "",
        "chat_id": _get(_TELEGRAM_CHAT),
    }


@bean
class SystemSettingsUseCaseImpl(SystemSettingsUseCase):
    check_permissions_uc: CheckAccountPermissionUseCase
    get_user_action: GetUserAction
    user_repo: DBUserRepo

    def get_telegram(self, session: Session) -> dict:
        self._editor(session)
        return _public_telegram()

    def save_telegram(self, session: Session, body: dict) -> dict:
        self._editor(session)
        token = _clean(body.get("token"))
        if token:
            _put(_TELEGRAM_TOKEN, token)
        _put(_TELEGRAM_CHAT, _clean(body.get("chat_id")))
        return _public_telegram()

    def get_mail(self, session: Session) -> dict:
        self._editor(session)
        return _public_mail()

    def save_mail(self, session: Session, body: dict) -> dict:
        self._editor(session)
        port = _clean(body.get("port")) or "587"
        try:
            int(port)
        except ValueError:
            raise CoreException(message="SMTP port must be a number")
        _put(_SMTP_HOST, _clean(body.get("host")))
        _put(_SMTP_PORT, port)
        _put(_SMTP_USER, _clean(body.get("username")))
        _put(_SMTP_FROM, _clean(body.get("from")))
        _put(_SMTP_TLS, "true" if body.get("tls", True) else "false")
        password = body.get("password")
        if isinstance(password, str) and password != "":
            _put(_SMTP_PASSWORD, password)
        return _public_mail()

    def send_test_mail(self, session: Session, to: str) -> dict:
        self._editor(session)
        send_mail(to, "Allgreen SMTP test", "Allgreen can send mail with the saved SMTP settings.")
        return {"sent": True}

    def runtime(self, session: Session) -> dict:
        self._service_only(session)
        mail = _smtp()
        return {
            "telegram_token": _get(_TELEGRAM_TOKEN),
            "telegram_chat_id": _get(_TELEGRAM_CHAT),
            "smtp": mail,
            "glitchtip_email_url": glitchtip_email_url(mail),
        }

    def _editor(self, session: Session):
        session = self.get_user_action.run(session)
        account = session.account
        if account and account.username in getattr(self.user_repo, "_service_users", {}):
            return session
        self.check_permissions_uc.check_permission(session, USER_PERMISSION_USER_CU)
        return session

    def _service_only(self, session: Session):
        session = self.get_user_action.run(session)
        account = session.account
        if not account or account.username not in getattr(self.user_repo, "_service_users", {}):
            raise CoreException(message="Access denied")
        return session
