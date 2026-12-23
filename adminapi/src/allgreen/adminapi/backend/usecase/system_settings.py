import hashlib
import hmac
import json
import os
import re
import secrets
import smtplib
import ssl
import subprocess
from datetime import datetime, timedelta
from email.message import EmailMessage
from typing import Protocol
from urllib.parse import quote

from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException
from src.mybootstrap_pyauth_itskovichanton.entities import Session
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction

from src.allgreen.adminapi.backend.entity.common import USER_PERMISSION_USER_CU
from src.allgreen.adminapi.backend.repo.machine_catalog import MachineCatalogM
from src.allgreen.adminapi.backend.repo.schema import CategoryM, SystemSettingM, UserM
from src.allgreen.adminapi.backend.repo.user import DBUserRepo
from src.allgreen.adminapi.backend.repo.user_permission import UserPermissionRepo
from src.allgreen.adminapi.backend.usecase.check_account_permission import CheckAccountPermissionUseCase
from src.allgreen.adminapi.backend.usecase.manage_users import _telegram_name

_TELEGRAM_TOKEN = "telegram.token"
_TELEGRAM_CHAT = "telegram.chat_id"
_TELEGRAM_BOT_USERNAME = "telegram.bot_username"
_TELEGRAM_GROUP = "telegram.group_chat_id"
_TELEGRAM_GROUP_TITLE = "telegram.group_title"
_TELEGRAM_PAIR_HASH = "telegram.pairing_hash"
_TELEGRAM_PAIR_EXPIRES = "telegram.pairing_expires"
_TELEGRAM_TOPICS = "telegram.topics"
_TELEGRAM_KEYED_MESSAGES = "telegram.keyed_messages"
_STICKY_KEY_PREFIX = "machine-healthcheck:"
_PAIRING_TTL = timedelta(minutes=10)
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

    def issue_pairing_code(self, session: Session) -> dict:
        ...

    def unbind_telegram_group(self, session: Session) -> dict:
        ...

    def claim_telegram_group(self, session: Session, code: str, chat_id: int, title: str,
                             telegram_username: str) -> dict:
        ...

    def sync_telegram_topic(self, session: Session, chat_id: int, thread_id: int, title: str) -> dict:
        ...

    def save_telegram_panel_message(self, session: Session, chat_id: int, category: str,
                                    thread_id: int, message_id: int) -> dict:
        ...

    def save_telegram_keyed_message(self, session: Session, chat_id: int, key: str,
                                    thread_id, message_id) -> dict:
        ...

    def telegram_actor(self, session: Session, telegram_username: str) -> dict:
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

    def require_editor(self, session: Session) -> Session:
        """Same check as the mail and Telegram settings."""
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


def smtp_ready() -> bool:
    mail = _smtp()
    return bool(mail["host"] and mail["from"])


def send_mail(to: str, subject: str, body: str) -> dict:
    return send_mail_with_attachment(to, subject, body)


def send_mail_with_attachment(to: str, subject: str, body: str, html: str | None = None,
                              attachments: list[tuple[str, bytes, str]] | None = None) -> dict:
    """attachments: (filename, data, MIME type such as application/pdf)."""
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
    if html:
        message.add_alternative(html, subtype="html")
    for filename, data, mime in attachments or []:
        maintype, _, subtype = (mime or "application/octet-stream").partition("/")
        message.add_attachment(data, maintype=maintype, subtype=subtype or "octet-stream", filename=filename)
    return _deliver(mail, message)


def _ssl_context() -> ssl.SSLContext:
    """Default TLS, then the older AES256-SHA suite this SMTP host still offers."""
    context = ssl.create_default_context()
    try:
        context.set_ciphers("DEFAULT:@SECLEVEL=0")
    except ssl.SSLError:
        pass
    return context


def _deliver(mail: dict, message: EmailMessage) -> dict:
    port = int(mail.get("port") or 587)
    context = _ssl_context()
    try:
        # Port 465 is implicit TLS. STARTTLS belongs on 587 and similar ports.
        if port == 465:
            client = smtplib.SMTP_SSL(mail["host"], port, timeout=20, context=context)
        else:
            client = smtplib.SMTP(mail["host"], port, timeout=20)
        with client:
            client.ehlo()
            if mail["tls"] and port != 465:
                client.starttls(context=context)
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


def category_code(title: str, categories: list[tuple[str | None, str | None]]) -> str | None:
    """The topic title binds only when it equals the category code, the whole string."""
    wanted = (title or "").strip()
    if not wanted:
        return None
    for strid, name in categories:
        code = (strid or "").strip() or (name or "").strip()
        if code and code == wanted:
            return code
    return None


def _category_pairs() -> list[tuple[str | None, str | None]]:
    """Codes for topic titles: service catalog + distinct machine.category values.

    The control panel routes by machine.category, so a topic must match that
    string even when the service CategoryM catalog has no such row.
    """
    pairs = [(row.strid, row.name) for row in CategoryM.select()]
    seen = {
        ((strid or "").strip() or (name or "").strip())
        for strid, name in pairs
        if (strid or "").strip() or (name or "").strip()
    }
    for row in MachineCatalogM.select(MachineCatalogM.category).distinct():
        code = (row.category or "").strip()
        if code and code not in seen:
            pairs.append((code, code))
            seen.add(code)
    return pairs


def _codes() -> list[str]:
    found = []
    for strid, name in _category_pairs():
        code = (strid or "").strip() or (name or "").strip()
        if code and code not in found:
            found.append(code)
    return sorted(found)


def _topics() -> dict:
    raw = _get(_TELEGRAM_TOPICS)
    if not raw:
        return {}
    try:
        loaded = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _sticky_key(key: str) -> str:
    text = _clean(key)
    if not text.startswith(_STICKY_KEY_PREFIX) or len(text) > 200:
        return ""
    return text


def _keyed_messages() -> dict:
    raw = _get(_TELEGRAM_KEYED_MESSAGES)
    if not raw:
        return {}
    try:
        loaded = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if not isinstance(loaded, dict):
        return {}
    cleaned = {}
    for key, item in loaded.items():
        sticky = _sticky_key(str(key))
        if not sticky or not isinstance(item, dict):
            continue
        try:
            chat_id = int(item.get("chat_id"))
            msg_id = int(item.get("msg_id"))
        except (TypeError, ValueError):
            continue
        thread_id = item.get("thread_id")
        if thread_id is not None:
            try:
                thread_id = int(thread_id)
            except (TypeError, ValueError):
                continue
        cleaned[sticky] = {"chat_id": chat_id, "thread_id": thread_id, "msg_id": msg_id}
    return cleaned


def _thread_map(topics: dict) -> dict:
    mapped = {}
    for key, item in topics.items():
        if not isinstance(item, dict):
            continue
        try:
            mapped[str(key)] = int(item.get("thread_id"))
        except (TypeError, ValueError):
            continue
    return mapped


def _panel_map(topics: dict) -> dict:
    mapped = {}
    for key, item in topics.items():
        if not isinstance(item, dict):
            continue
        raw = item.get("panel_message_id")
        if raw is None:
            continue
        try:
            mapped[str(key)] = int(raw)
        except (TypeError, ValueError):
            continue
    return mapped


def _hash_code(code: str) -> str:
    return hashlib.sha256(code.strip().encode()).hexdigest()


def _drop(key: str):
    SystemSettingM.delete().where(SystemSettingM.key == key).execute()


def _clear_group():
    _drop(_TELEGRAM_GROUP)
    _drop(_TELEGRAM_GROUP_TITLE)
    _drop(_TELEGRAM_TOPICS)
    _drop(_TELEGRAM_KEYED_MESSAGES)
    _drop(_TELEGRAM_PAIR_HASH)
    _drop(_TELEGRAM_PAIR_EXPIRES)
    _drop(_TELEGRAM_CHAT)


def _public_topics(topics: dict | None = None) -> list[dict]:
    rows = []
    for key, item in (topics if topics is not None else _topics()).items():
        if not isinstance(item, dict):
            continue
        try:
            thread_id = int(item.get("thread_id"))
        except (TypeError, ValueError):
            continue
        rows.append({
            "category": str(key),
            "title": str(item.get("title") or key),
            "thread_id": thread_id,
        })
    rows.sort(key=lambda row: row["category"])
    return rows


def _refresh_bot_username(token: str | None = None) -> str:
    """Ask Telegram who this token is. Needed so Settings can show /claim@bot."""
    import urllib.error
    import urllib.request

    token = _clean(token) or _get(_TELEGRAM_TOKEN)
    if not token:
        return _get(_TELEGRAM_BOT_USERNAME)
    try:
        with urllib.request.urlopen(
            f"https://api.telegram.org/bot{token}/getMe", timeout=15,
        ) as response:
            payload = json.loads(response.read().decode())
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        return _get(_TELEGRAM_BOT_USERNAME)
    if not isinstance(payload, dict) or not payload.get("ok"):
        return _get(_TELEGRAM_BOT_USERNAME)
    username = _clean((payload.get("result") or {}).get("username")).lstrip("@")
    if username:
        _put(_TELEGRAM_BOT_USERNAME, username)
    return username or _get(_TELEGRAM_BOT_USERNAME)


def _claim_command(code: str, bot_username: str | None = None) -> str:
    bot = _clean(bot_username or _get(_TELEGRAM_BOT_USERNAME)).lstrip("@")
    code = _clean(code)
    if bot and code:
        return f"/claim@{bot} {code}"
    if code:
        return f"/claim {code}"
    return ""


def _public_telegram() -> dict:
    token = _get(_TELEGRAM_TOKEN)
    bot_username = _get(_TELEGRAM_BOT_USERNAME)
    if token and not bot_username:
        bot_username = _refresh_bot_username(token)
    return {
        "token_set": bool(token),
        "token_hint": token[-4:] if len(token) >= 4 else "",
        "bot_username": bot_username,
        "group_chat_id": _get(_TELEGRAM_GROUP),
        "group_title": _get(_TELEGRAM_GROUP_TITLE),
        "topics": _public_topics(),
    }


def _verified_user(telegram_username: str):
    from peewee import fn
    name = _telegram_name(telegram_username)
    if not name:
        return None
    return (UserM.select()
            .where((fn.LOWER(UserM.telegram_username) == name) & UserM.deleted_at.is_null())
            .first())


@bean
class SystemSettingsUseCaseImpl(SystemSettingsUseCase):
    check_permissions_uc: CheckAccountPermissionUseCase
    get_user_action: GetUserAction
    user_repo: DBUserRepo
    user_permission_repo: UserPermissionRepo

    def get_telegram(self, session: Session) -> dict:
        self._editor(session)
        return _public_telegram()

    def save_telegram(self, session: Session, body: dict) -> dict:
        self._editor(session)
        token = _clean(body.get("token"))
        if token:
            _put(_TELEGRAM_TOKEN, token)
            _refresh_bot_username(token)
        return _public_telegram()

    def issue_pairing_code(self, session: Session) -> dict:
        self._editor(session)
        bot_username = _get(_TELEGRAM_BOT_USERNAME) or _refresh_bot_username()
        if not _get(_TELEGRAM_TOKEN):
            raise CoreException(message="Save the bot token first")
        if not bot_username:
            raise CoreException(message="Could not read the bot username from Telegram. Check the token.")
        code = secrets.token_hex(5)
        expires = datetime.now() + _PAIRING_TTL
        _put(_TELEGRAM_PAIR_HASH, _hash_code(code))
        _put(_TELEGRAM_PAIR_EXPIRES, expires.isoformat(timespec="seconds"))
        command = _claim_command(code, bot_username)
        return {
            "code": code,
            "expires_at": expires.isoformat(timespec="seconds"),
            "bot_username": bot_username,
            "command": command,
        }

    def unbind_telegram_group(self, session: Session) -> dict:
        self._editor(session)
        _clear_group()
        return _public_telegram()

    def claim_telegram_group(self, session: Session, code: str, chat_id: int, title: str,
                             telegram_username: str) -> dict:
        self._service_only(session)
        row = _verified_user(telegram_username)
        if row is None:
            return {"ok": False, "reason": "unknown"}
        if not row.telegram_chat_id:
            return {"ok": False, "reason": "unverified"}
        offered = _clean(code).lower()
        stored = _get(_TELEGRAM_PAIR_HASH)
        digest = _hash_code(offered) if offered else ""
        if not stored or len(stored) != len(digest) or not hmac.compare_digest(stored, digest):
            return {"ok": False, "reason": "code"}
        try:
            expires = datetime.fromisoformat(_get(_TELEGRAM_PAIR_EXPIRES))
        except ValueError:
            return {"ok": False, "reason": "code"}
        if datetime.now() > expires:
            return {"ok": False, "reason": "expired"}
        try:
            parsed_chat = int(chat_id)
        except (TypeError, ValueError):
            raise CoreException(message="chat_id is required")
        _clear_group()
        _put(_TELEGRAM_GROUP, str(parsed_chat))
        _put(_TELEGRAM_GROUP_TITLE, _clean(title)[:200])
        _put(_TELEGRAM_TOPICS, "{}")
        return {
            "ok": True,
            "chat_id": parsed_chat,
            "title": _get(_TELEGRAM_GROUP_TITLE),
            "topics": {},
            "categories": _codes(),
        }

    def sync_telegram_topic(self, session: Session, chat_id: int, thread_id: int, title: str) -> dict:
        self._service_only(session)
        try:
            parsed_chat = int(chat_id)
            parsed_thread = int(thread_id)
        except (TypeError, ValueError):
            return {"ok": False, "reason": "chat"}
        if str(parsed_chat) != _get(_TELEGRAM_GROUP):
            return {"ok": False, "reason": "chat"}
        topics = _topics()
        removed = None
        preserved_panel = None
        for key, item in list(topics.items()):
            if isinstance(item, dict) and str(item.get("thread_id")) == str(parsed_thread):
                removed = str(key)
                preserved_panel = item.get("panel_message_id")
                del topics[key]
        code = category_code(title, _category_pairs())
        if code:
            entry = {"thread_id": parsed_thread, "title": (title or "").strip()}
            if removed == code and preserved_panel is not None:
                entry["panel_message_id"] = preserved_panel
            topics[code] = entry
        _put(_TELEGRAM_TOPICS, json.dumps(topics, ensure_ascii=False))
        return {
            "ok": True,
            "bound": code,
            "removed": removed if removed != code else None,
            "topics": _thread_map(topics),
            "panels": _panel_map(topics),
            "categories": _codes(),
        }

    def save_telegram_panel_message(self, session: Session, chat_id: int, category: str,
                                    thread_id: int, message_id: int) -> dict:
        self._service_only(session)
        try:
            parsed_chat = int(chat_id)
            parsed_thread = int(thread_id)
            parsed_msg = int(message_id)
        except (TypeError, ValueError):
            return {"ok": False}
        code = _clean(category)
        if not code or str(parsed_chat) != _get(_TELEGRAM_GROUP):
            return {"ok": False}
        topics = _topics()
        item = topics.get(code)
        if not isinstance(item, dict) or str(item.get("thread_id")) != str(parsed_thread):
            return {"ok": False}
        item["panel_message_id"] = parsed_msg
        topics[code] = item
        _put(_TELEGRAM_TOPICS, json.dumps(topics, ensure_ascii=False))
        return {"ok": True, "panels": _panel_map(topics)}

    def save_telegram_keyed_message(self, session: Session, chat_id: int, key: str,
                                    thread_id, message_id) -> dict:
        self._service_only(session)
        sticky = _sticky_key(key)
        try:
            parsed_chat = int(chat_id)
        except (TypeError, ValueError):
            return {"ok": False}
        if not sticky or str(parsed_chat) != _get(_TELEGRAM_GROUP):
            return {"ok": False}
        stored = _keyed_messages()
        if message_id in (None, "", 0, "0"):
            stored.pop(sticky, None)
        else:
            try:
                parsed_msg = int(message_id)
            except (TypeError, ValueError):
                return {"ok": False}
            parsed_thread = None
            if thread_id not in (None, ""):
                try:
                    parsed_thread = int(thread_id)
                except (TypeError, ValueError):
                    return {"ok": False}
            stored[sticky] = {
                "chat_id": parsed_chat,
                "thread_id": parsed_thread,
                "msg_id": parsed_msg,
            }
        _put(_TELEGRAM_KEYED_MESSAGES, json.dumps(stored, ensure_ascii=False))
        return {"ok": True, "messages": stored}

    def telegram_actor(self, session: Session, telegram_username: str) -> dict:
        self._service_only(session)
        row = _verified_user(telegram_username)
        if row is None:
            return {"ok": False, "verified": False, "permissions": []}
        return {
            "ok": True,
            "verified": bool(row.telegram_chat_id),
            "username": row.username,
            "permissions": self.user_permission_repo.names(row.id),
        }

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
        topics = _topics()
        return {
            "telegram_token": _get(_TELEGRAM_TOKEN),
            "telegram_chat_id": _get(_TELEGRAM_GROUP),
            "telegram_topics": _thread_map(topics),
            "telegram_panels": _panel_map(topics),
            "telegram_keyed_messages": _keyed_messages(),
            "smtp": mail,
            "glitchtip_email_url": glitchtip_email_url(mail),
        }

    def require_editor(self, session: Session) -> Session:
        return self._editor(session)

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
