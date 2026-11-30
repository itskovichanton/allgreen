import os
import re
import smtplib
import subprocess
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

    def apply_glitchtip(self, session: Session) -> dict:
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


def mask_email_url(url: str) -> str:
    matched = re.match(r"^([a-z0-9+]+://)([^:@/]+):([^@]+)@(.+)$", url, re.IGNORECASE)
    if not matched:
        return url
    return f"{matched.group(1)}{matched.group(2)}:********@{matched.group(4)}"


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


def _login_if_offered(client: smtplib.SMTP, mail: dict) -> bool:
    if not mail["username"]:
        return False
    # Port 25 relays often accept mail from a trusted host and do not advertise AUTH.
    # Calling login() there raises "SMTP AUTH extension not supported by server."
    if not client.has_extn("auth"):
        return False
    client.login(mail["username"], mail["password"])
    return True


def send_mail(to: str, subject: str, body: str) -> dict:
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
    try:
        with smtplib.SMTP(mail["host"], mail["port"], timeout=20) as client:
            client.ehlo()
            if mail["tls"]:
                client.starttls()
                client.ehlo()
            used_auth = _login_if_offered(client, mail)
            client.send_message(message)
    except (OSError, smtplib.SMTPException) as exc:
        raise CoreException(message=str(exc))
    return {"sent": True, "auth": used_auth}


def _write_env(path: str, key: str, value: str):
    if not os.path.isfile(path):
        raise CoreException(message=f"{path} was not found")
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    line = f"{key}={value}"
    pattern = re.compile(rf"^{re.escape(key)}=.*$", re.MULTILINE)
    if pattern.search(text):
        text = pattern.sub(line, text, count=1)
    else:
        if text and not text.endswith("\n"):
            text += "\n"
        text += line + "\n"
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def _compose_project() -> str:
    configured = os.environ.get("COMPOSE_PROJECT_NAME", "").strip()
    if configured:
        return configured
    hostname = os.environ.get("HOSTNAME", "").strip()
    if hostname:
        try:
            completed = subprocess.run(
                [
                    "docker", "inspect", "-f",
                    '{{index .Config.Labels "com.docker.compose.project"}}',
                    hostname,
                ],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            project = (completed.stdout or "").strip()
            if completed.returncode == 0 and project and project != "<no value>":
                return project
        except (OSError, subprocess.TimeoutExpired):
            pass
    return "allgreen"


def apply_glitchtip_container() -> dict:
    directory = os.environ.get("ALLGREEN_DIR", "")
    if not directory:
        raise CoreException(message="ALLGREEN_DIR is not set")
    _write_env(os.path.join(directory, ".env"), "GLITCHTIP_EMAIL_URL", glitchtip_email_url())
    try:
        completed = subprocess.run(
            ["docker", "compose", "-p", _compose_project(), "up", "-d", "glitchtip"],
            cwd=directory,
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
    except FileNotFoundError:
        raise CoreException(message="docker is not available in the admin API container")
    except subprocess.TimeoutExpired:
        raise CoreException(message="docker compose up -d glitchtip timed out")
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "docker compose failed").strip()
        raise CoreException(message=detail[-500:])
    return {"restarted": True}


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
        "glitchtip_email_url_masked": mask_email_url(glitchtip_email_url(mail)),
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
        return send_mail(to, "Allgreen SMTP test", "Allgreen can send mail with the saved SMTP settings.")

    def apply_glitchtip(self, session: Session) -> dict:
        self._editor(session)
        return apply_glitchtip_container()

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
