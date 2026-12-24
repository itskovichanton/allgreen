import datetime

from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_core_itskovichanton.redis_service import RedisService
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from src.allgreen.alerts.backend.apis.adminapi import AdminApi
from src.allgreen.alerts.backend.usecase.telegrambot import TelegramBotClient

TAKE_ACTION = "duty_take"
_TAKE_TTL_SEC = 3 * 24 * 3600


def _clean(value) -> str:
    return str(value or "").strip()


def _scope(take: dict) -> dict:
    ips = take.get("machine_ips") if isinstance(take.get("machine_ips"), list) else []
    return {
        "kind": _clean(take.get("kind")),
        "service": _clean(take.get("service")),
        "ip": _clean(take.get("ip")),
        "machine_ips": [_clean(item) for item in ips if _clean(item)],
    }


def _reply_text(result: dict) -> str:
    nick = _clean(result.get("telegram_username")).lstrip("@")
    if nick:
        first = f"@{nick} took this."
    else:
        name = _clean(result.get("name")) or "Someone"
        first = f"{name} took this. They have no Telegram username."
    return f"{first}\n{_clean(result.get('duty_line'))}".strip()


@bean
class DutyTakes:
    """Take on problem messages. Every copy keeps the button; a take replies under each copy.

    Redis ``tg_duty_takes`` maps a problem key to its scope, the current holder,
    and the chat_id -> message_id of every copy that was sent.
    """

    tg: TelegramBotClient
    admin: AdminApi
    redis_service: RedisService
    logger_service: LoggerService

    def init(self, **kwargs):
        self._logger = self.logger_service.get_file_logger("duty-takes")
        self._takes = self.redis_service.make_map(
            value_class=dict, hname="tg_duty_takes", deserializer=lambda _vc, value: value,
        )
        self.tg.add_private_callback(self._on_button)

    @staticmethod
    def problem_key(take) -> str:
        return _clean(take.get("key"))[:300] if isinstance(take, dict) else ""

    def button(self, chat_id: int, problem_key: str) -> InlineKeyboardButton:
        return InlineKeyboardButton(
            "Take",
            callback_data=self.tg.register_callback_data(
                action=TAKE_ACTION,
                key=problem_key,
                chat_id=int(chat_id),
            ),
        )

    def remember(self, problem_key: str, take: dict, chat_id: int, sent):
        message_id = getattr(sent, "message_id", None) or getattr(sent, "msg_id", None)
        if not problem_key or not message_id:
            return
        record = self._takes.get(problem_key) or {}
        record["scope"] = _scope(take)
        copies = record.get("copies") if isinstance(record.get("copies"), dict) else {}
        copies[str(int(chat_id))] = int(message_id)
        record["copies"] = copies
        self._takes.set(problem_key, record, ttl=_TAKE_TTL_SEC)

    def forget(self, problem_key: str, chat_id: int):
        record = self._takes.get(problem_key) if problem_key else None
        if not record:
            return
        copies = record.get("copies") if isinstance(record.get("copies"), dict) else {}
        if copies.pop(str(int(chat_id)), None) is None:
            return
        record["copies"] = copies
        self._takes.set(problem_key, record, ttl=_TAKE_TTL_SEC)

    async def send(self, chat_id: int, text: str, take: dict) -> dict:
        """A keyed private problem message with Take. A later message with the same key edits it."""
        try:
            chat_id = int(chat_id)
        except (TypeError, ValueError):
            return {"ok": False}
        key = self.problem_key(take)
        text = _clean(text)
        if chat_id <= 0 or not key or not text:
            return {"ok": False}
        markup = InlineKeyboardMarkup([[self.button(chat_id, key)]])
        sent = await self.tg.upsert_dm(chat_id, text[:3500], f"take:{chat_id}:{key}", markup, _TAKE_TTL_SEC)
        if sent is None:
            return {"ok": False}
        self.remember(key, take, chat_id, sent)
        return {"ok": True}

    async def _on_button(self, update, context, value: dict):
        value = value or {}
        if value.get("action") != TAKE_ACTION:
            return False
        query = update.callback_query if update is not None else None
        try:
            note = await self._take(update, value)
        except Exception:
            self._logger.exception("take button")
            note = "Could not do that"
        if query is not None:
            try:
                await query.answer(note or "")
            except Exception:
                self._logger.exception("take button answer")
        return True

    async def _take(self, update, value: dict) -> str:
        chat = update.effective_chat if update is not None else None
        try:
            chat_id = int(getattr(chat, "id", 0) or 0)
            owner = int(value.get("chat_id") or 0)
        except (TypeError, ValueError):
            return "This button is not yours"
        if owner != chat_id or chat_id <= 0:
            return "This button is not yours"
        user = update.effective_user if update is not None else None
        username = _clean(getattr(user, "username", None))
        if not username:
            return "Set a Telegram username first"
        key = _clean(value.get("key"))
        record = self._takes.get(key) if key else None
        if not record:
            return "This problem is gone"
        try:
            result = self.admin.take_problem(username, record.get("scope") or {})
        except Exception:
            self._logger.exception("take problem %s", key)
            return "The directory is not reachable right now"
        if not result.get("ok"):
            reason = result.get("reason")
            if reason == "unverified":
                return "This Telegram account is not registered"
            if reason == "duty":
                return "You are not on duty for this"
            return "Could not take this"
        record = self._takes.get(key) or record
        holder = record.get("holder") if isinstance(record.get("holder"), dict) else {}
        if holder.get("user_id") == result.get("user_id"):
            return "You already have this"
        record["holder"] = {
            "user_id": result.get("user_id"),
            "name": _clean(result.get("name")),
            "telegram_username": _clean(result.get("telegram_username")),
            "role": _clean(result.get("role")),
            "at": datetime.datetime.now().isoformat(timespec="seconds"),
        }
        self._takes.set(key, record, ttl=_TAKE_TTL_SEC)
        text = _reply_text(result)
        copies = record.get("copies") if isinstance(record.get("copies"), dict) else {}
        for copy_chat, message_id in list(copies.items()):
            try:
                await self.tg.reply_dm(int(copy_chat), int(message_id), text)
            except Exception:
                self._logger.info("take reply to %s/%s was not sent", copy_chat, message_id)
        return "Taken"
