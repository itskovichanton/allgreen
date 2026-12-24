import asyncio
import datetime
import hashlib
import html
import io
import json
import re
import threading
from collections import deque
from dataclasses import dataclass
from time import sleep
from typing import Protocol

from fastcore.parallel import threaded
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_core_itskovichanton.redis_service import RedisService
from src.mybootstrap_core_itskovichanton.utils import trim_string
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from telegram import Bot, Update, Message, Chat, InlineKeyboardMarkup, InputFile, ReplyParameters
from telegram.constants import ParseMode
from telegram.error import NetworkError, RetryAfter, TimedOut
from telegram.ext import ContextTypes, Application, CallbackQueryHandler, CommandHandler, MessageHandler, filters
from telegram.helpers import escape_markdown
from telegram.request import HTTPXRequest

from src.allgreen.alerts.backend.apis.adminapi import AdminApi

_SEND_INTERVAL_SEC = 2
_DUP_SUPPRESS_SEC = 5 * 60
_RETRY_AFTER_RE = re.compile(r"retry in (\d+(?:\.\d+)?) second", re.IGNORECASE)

_ignored_errors = ("Unknown error in HTTP implementation", "not found", "Timed")
_special_chars = """_*[]()~`><#+-=|{}.!"""


def _tg_escape(text: str) -> str:
    return escape_markdown(text, version=2)


def _retry_wait(ex: BaseException):
    text = str(ex)
    if "Flood control" in text or "Pool timeout" in text or "Timed out" in text:
        found = _RETRY_AFTER_RE.search(text)
        if found:
            return max(float(found.group(1)), _SEND_INTERVAL_SEC)
        return _SEND_INTERVAL_SEC
    return None


def _message_gone(ex: BaseException) -> bool:
    text = str(ex).lower()
    return any(phrase in text for phrase in (
        "message to edit not found",
        "message to be edited not found",
        "message to delete not found",
        "message_id_invalid",
        "message identifier is not specified",
        "message can't be found",
        "message not found",
    ))


_STICKY_TTL_SEC = 24 * 3600


def _sticky_alert_key(key) -> bool:
    return str(key or "").startswith("machine-healthcheck:")


def _prepare_text(text: str, ttl_sec=None) -> str:
    text = text.strip()
    # Sticky status messages stay in the topic and are edited in place.
    # A countdown footer would change on every refresh and is misleading.
    if ttl_sec and float(ttl_sec) < _STICKY_TTL_SEC:
        text += f"\n\n~disappears in {ttl_sec} sec~"
    return _tg_escape(trim_string(text, limit=4000))


class TelegramBotClient(Protocol):

    def bot(self) -> Bot:
        ...

    def app(self) -> Application:
        ...

    def register_callback_data(self, **kwargs) -> str:
        ...

    def add_callback(self, callback):
        ...

    def add_private_callback(self, callback):
        ...

    async def send_msg(self, text: str, reply_markup=None, thread=None, is_error=False, key=None,
                       ttl_sec=None, dedupe: bool = True):
        ...

    async def delete_msg(self, msg_id, thread=None, key=None, chat_id=None) -> bool:
        ...

    async def pin_message(self, message_id: int, chat_id=None) -> bool:
        ...

    async def unpin_message(self, message_id: int, chat_id=None) -> bool:
        ...

    async def send_error(self, text: str | BaseException, thread=None):
        ...

    def add_command_handler(self, command, handler, filters=None, group: int = 0):
        ...

    def has_work_group(self) -> bool:
        ...

    def work_chat_id(self) -> int | None:
        ...

    def set_work_group(self, chat_id, threads: dict | None, panels: dict | None = None):
        ...

    def work_threads(self) -> dict[str, int]:
        ...

    def panel_message_id(self, category: str) -> int | None:
        ...

    def remember_panel_message(self, category: str, message_id: int):
        ...

    def seed_message(self, key: str, msg_id: int, thread_id: int, chat_id: int | None = None,
                     ttl_sec: float = 30e6):
        ...

    def restore_keyed_messages(self, messages: dict | None):
        ...

    def category_of(self, thread_id) -> str | None:
        ...

    def stored_message(self, key: str):
        ...

    def add_message_handler(self, handler):
        ...

    def add_status_handler(self, message_filter, handler):
        ...

    async def send_dm(self, chat_id: int, text: str):
        ...

    async def send_document(self, chat_id: int, data: bytes, filename: str, caption: str = ""):
        ...

    async def upsert_dm(self, chat_id: int, text: str, key: str, reply_markup=None, ttl_sec: int = 600):
        ...

    async def dismiss_dm(self, chat_id: int, key: str):
        ...

    async def reply_dm(self, chat_id: int, message_id: int, text: str):
        ...


@dataclass
class Config:
    token: str = ""
    work_group_chat_id: int = None
    work_group_threads: dict[str, int] = None
    polling: bool = True


@dataclass
class _Msg:
    thread_id: int
    msg_id: int
    ttl_sec: int
    updated_at: datetime.datetime
    text: str = None
    chat_id: int = None


_ignored_messages = [
    'be deleted',
    'Message to delete not found',
    'different event loop',
    'Flood',
    'control'
]


@bean(cfg=("telegram", Config, Config()))
class TelegramBotClientImpl(TelegramBotClient):
    redis_service: RedisService
    logger_service: LoggerService
    admin: AdminApi

    def init(self, **kwargs):
        self._bot = None
        self._application = None
        self._loop = None
        self._active_token = ""
        self._handler_adders = []
        self._private_callbacks = []
        self._pending_calls = deque()
        self._pending_lock = threading.Lock()
        self._wake = None
        self._recent_texts: dict[str, datetime.datetime] = {}
        self._recent_lock = threading.Lock()
        self._panel_ids: dict[str, int] = {}
        self._keyed_messages: dict[str, dict] = {}
        self._button_callbacks = self.redis_service.make_map(value_class=dict, hname="tg_button_callbacks",
                                                             deserializer=None)
        self._msgs = self.redis_service.make_map(value_class=_Msg, hname="tg_msgs")
        self._logger = self.logger_service.get_file_logger("tgtg")
        token = (self.cfg.token or "").strip()
        if token and token != "change-me":
            try:
                self.apply(token, None, {})
            except BaseException:
                # A timeout here used to kill the process before the HTTP server
                # listened. The settings watcher retries the same token.
                self._logger.exception("telegram is not reachable; the alerts API will start without the bot")

    def set_work_group(self, chat_id, threads: dict | None, panels: dict | None = None):
        parsed_chat = int(chat_id) if str(chat_id or "").strip() else None
        parsed = {}
        for key, value in (threads or {}).items():
            try:
                parsed[str(key)] = int(value)
            except (TypeError, ValueError):
                continue
        self.cfg.work_group_chat_id = parsed_chat
        self.cfg.work_group_threads = parsed
        if panels is not None:
            parsed_panels = {}
            for key, value in panels.items():
                try:
                    parsed_panels[str(key)] = int(value)
                except (TypeError, ValueError):
                    continue
            self._panel_ids = parsed_panels
            if parsed_chat:
                for category, msg_id in parsed_panels.items():
                    thread_id = parsed.get(category)
                    if thread_id:
                        self.seed_message(f"control-panel:{category}", msg_id, thread_id, chat_id=parsed_chat)

    def work_threads(self) -> dict[str, int]:
        return dict(self.cfg.work_group_threads or {})

    def panel_message_id(self, category: str) -> int | None:
        return self._panel_ids.get(str(category))

    def remember_panel_message(self, category: str, message_id: int):
        if category and message_id:
            self._panel_ids[str(category)] = int(message_id)

    def seed_message(self, key: str, msg_id: int, thread_id: int, chat_id: int | None = None,
                     ttl_sec: float = 30e6):
        """Restore a persisted message handle into Redis when Redis is empty or points elsewhere."""
        if not key or not msg_id:
            return
        existing = self._msgs.get(str(key))
        target_chat = int(chat_id) if chat_id else self.cfg.work_group_chat_id
        if existing is not None:
            same_chat = (getattr(existing, "chat_id", None) in (None, target_chat))
            same_thread = (existing.thread_id == int(thread_id))
            if same_chat and same_thread:
                return
        self._msgs.set(str(key), _Msg(
            thread_id=int(thread_id),
            msg_id=int(msg_id),
            ttl_sec=ttl_sec,
            updated_at=datetime.datetime.now(),
            text="",
            chat_id=target_chat,
        ))

    def restore_keyed_messages(self, messages: dict | None):
        """Remember machine-health message ids saved in Postgres, and refill Redis when it is empty."""
        parsed = {}
        for key, item in (messages or {}).items():
            if not _sticky_alert_key(key) or not isinstance(item, dict):
                continue
            try:
                parsed[str(key)] = {
                    "chat_id": int(item.get("chat_id")),
                    "thread_id": None if item.get("thread_id") in (None, "") else int(item.get("thread_id")),
                    "msg_id": int(item.get("msg_id")),
                }
            except (TypeError, ValueError):
                continue
        self._keyed_messages = parsed
        chat_id = self.cfg.work_group_chat_id
        if not chat_id:
            return
        for key, item in parsed.items():
            if int(item["chat_id"]) != int(chat_id):
                continue
            if self._msgs.get(key) is not None:
                continue
            self._msgs.set(key, _Msg(
                thread_id=item["thread_id"],
                msg_id=item["msg_id"],
                ttl_sec=30 * 24 * 3600,
                updated_at=datetime.datetime.now(),
                text="",
                chat_id=chat_id,
            ))

    def _remember_sticky(self, key: str, chat_id: int, thread_id, msg_id: int):
        if not _sticky_alert_key(key) or not msg_id:
            return
        self._keyed_messages[str(key)] = {
            "chat_id": int(chat_id),
            "thread_id": None if thread_id in (None, "") else int(thread_id),
            "msg_id": int(msg_id),
        }
        try:
            self.admin.save_keyed_message(chat_id, key, thread_id, msg_id)
        except BaseException:
            self._logger.exception("could not persist telegram message %s", key)

    def _forget_sticky(self, key: str):
        if not _sticky_alert_key(key):
            return
        saved = self._keyed_messages.pop(str(key), None)
        chat_id = (saved or {}).get("chat_id") or self.cfg.work_group_chat_id
        if not chat_id:
            return
        try:
            self.admin.save_keyed_message(chat_id, key, None, None)
        except BaseException:
            self._logger.exception("could not forget telegram message %s", key)

    def category_of(self, thread_id) -> str | None:
        if thread_id is None:
            return None
        try:
            wanted = int(thread_id)
        except (TypeError, ValueError):
            return None
        for name, bound in self.work_threads().items():
            if bound == wanted:
                return name
        return None

    def stored_message(self, key: str):
        msg = self._msgs.get(str(key)) if key else None
        if not msg:
            return None
        return msg.msg_id, msg.thread_id

    def apply(self, token: str, chat_id=None, threads: dict | None = None, panels: dict | None = None):
        token = (token or "").strip()
        if not token or token == "change-me":
            return
        self.set_work_group(chat_id, threads, panels)
        self.cfg.token = token
        if token == self._active_token and self._application is not None:
            return
        if self._loop is None:
            self._loop = asyncio.new_event_loop()
            self._start_polling()
            self._start_processing_msgs()
            for _ in range(50):
                if self._loop.is_running():
                    break
                sleep(0.05)
        future = asyncio.run_coroutine_threadsafe(self._swap(token), self._loop)
        future.result(timeout=60)

    async def _swap(self, token: str):
        if self._application is not None:
            try:
                if self._application.updater and self._application.updater.running:
                    await self._application.updater.stop()
                await self._application.stop()
                await self._application.shutdown()
            except BaseException:
                self._logger.exception("telegram restart")
        self._bot = Bot(token=token, request=HTTPXRequest(connection_pool_size=8, pool_timeout=30))
        self._application = Application.builder().token(token).build()
        for adder in self._handler_adders:
            adder(self._application)
        await self._application.initialize()
        await self._application.start()
        if self.cfg.polling:
            await self._application.updater.start_polling(
                drop_pending_updates=True, allowed_updates=Update.ALL_TYPES,
            )
        self._active_token = token
        if self._wake is None:
            self._loop.create_task(self._send_loop())

    async def _telegram(self, factory):
        """One Bot API call. At least 2 seconds between calls; the queue drops nothing."""
        caller_loop = asyncio.get_running_loop()
        done = caller_loop.create_future()
        with self._pending_lock:
            self._pending_calls.append((factory, caller_loop, done))
        wake = self._wake
        if wake is not None:
            self._loop.call_soon_threadsafe(wake.set)
        return await done

    async def _send_loop(self):
        self._wake = asyncio.Event()
        while True:
            with self._pending_lock:
                item = self._pending_calls.popleft() if self._pending_calls else None
            if item is None:
                self._wake.clear()
                with self._pending_lock:
                    if self._pending_calls:
                        continue
                await self._wake.wait()
                continue
            factory, caller_loop, done = item
            try:
                result = await self._call_until_sent(factory)
            except BaseException as ex:
                self._finish_call(caller_loop, done, error=ex)
            else:
                self._finish_call(caller_loop, done, result=result)
            await asyncio.sleep(_SEND_INTERVAL_SEC)

    async def _call_until_sent(self, factory):
        while True:
            try:
                return await factory()
            except RetryAfter as ex:
                await asyncio.sleep(max(float(ex.retry_after), _SEND_INTERVAL_SEC))
            except (TimedOut, NetworkError) as ex:
                wait = _retry_wait(ex)
                if wait is None:
                    raise
                await asyncio.sleep(wait)

    def _drop_duplicate(self, text: str) -> bool:
        now = datetime.datetime.now()
        with self._recent_lock:
            expired = [item for item, sent_at in self._recent_texts.items()
                       if (now - sent_at).total_seconds() >= _DUP_SUPPRESS_SEC]
            for item in expired:
                del self._recent_texts[item]
            if text in self._recent_texts:
                return True
            self._recent_texts[text] = now
            return False

    def _forget_text(self, text: str):
        with self._recent_lock:
            self._recent_texts.pop(text, None)

    def _finish_call(self, caller_loop, done, result=None, error=None):
        def apply():
            if done.done():
                return
            if error is None:
                done.set_result(result)
            else:
                done.set_exception(error)

        caller_loop.call_soon_threadsafe(apply)

    @threaded
    def _start_sender(self):
        asyncio.set_event_loop(self._loop)
        self._loop.create_task(self._send_loop())
        self._loop.run_forever()

    def register_callback_data(self, **kwargs) -> str:
        key = hashlib.sha256(json.dumps(kwargs, ensure_ascii=True).encode()).hexdigest()[:16]
        self._button_callbacks.set(key, kwargs)
        return key

    async def _error_handler(self, update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
        self._logger.error("Exception while handling an update:", exc_info=context.error)
        thread = None
        if isinstance(update, Update) and update.effective_message:
            thread = update.effective_message.message_thread_id
        brief = str(context.error).strip() or type(context.error).__name__
        if len(brief) > 500:
            brief = brief[:500] + "…"
        await self.send_error(brief, thread=thread)

    def add_callback(self, callback):
        async def handle_button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
            chat = update.effective_chat
            if chat is not None and chat.type == "private":
                query = update.callback_query
                if query is None:
                    return
                value = self._button_callbacks.get(query.data) or {}
                handled = False
                for private in list(self._private_callbacks):
                    try:
                        handled = bool(await private(update, context, value)) or handled
                    except Exception:
                        self._logger.exception("private button")
                        handled = True
                if not handled:
                    await query.answer()
                return
            if chat is None or chat.id != self.cfg.work_group_chat_id:
                return

            query = update.callback_query
            await query.answer()

            v = self._button_callbacks.get(query.data)
            if v:
                await callback(update, context, v)

        def adder(app, bound=handle_button_callback):
            app.add_handler(CallbackQueryHandler(bound))
            app.add_error_handler(self._error_handler)

        self._remember(adder)

    def add_private_callback(self, callback):
        self._private_callbacks.append(callback)

    def _remember(self, adder):
        self._handler_adders.append(adder)
        if self._application is not None:
            adder(self._application)

    def has_work_group(self) -> bool:
        return bool(self.cfg.work_group_chat_id)

    def work_chat_id(self) -> int | None:
        return self.cfg.work_group_chat_id

    def add_command_handler(self, command, handler, filters=None, group: int = 0):
        def adder(app, command=command, handler=handler, filters=filters, group=group):
            app.add_handler(CommandHandler(command, handler, filters=filters), group=group)

        self._remember(adder)

    def add_message_handler(self, handler):
        def adder(app, handler=handler):
            app.add_handler(MessageHandler(filters.ChatType.PRIVATE & filters.TEXT, handler))

        self._remember(adder)

    def add_status_handler(self, message_filter, handler):
        def adder(app, message_filter=message_filter, handler=handler):
            app.add_handler(MessageHandler(message_filter, handler))

        self._remember(adder)

    async def send_dm(self, chat_id: int, text: str):
        if self._bot is None or not chat_id:
            return None
        return await self._telegram(lambda: self._bot.send_message(chat_id=int(chat_id), text=text))

    async def send_document(self, chat_id: int, data: bytes, filename: str, caption: str = ""):
        if self._bot is None or not chat_id or not data:
            return None
        caption = (caption or "").strip()[:1024] or None

        # A retry reads the file again, so each attempt needs its own stream.
        return await self._telegram(lambda: self._bot.send_document(
            chat_id=int(chat_id),
            document=InputFile(io.BytesIO(data), filename=filename or "document.pdf"),
            caption=caption,
        ))

    def send_dm_blocking(self, chat_id: int, text: str):
        if self._bot is None or not chat_id or self._loop is None:
            return None
        future = asyncio.run_coroutine_threadsafe(self.send_dm(chat_id, text), self._loop)
        return future.result(timeout=60)

    async def upsert_dm(self, chat_id: int, text: str, key: str, reply_markup=None, ttl_sec: int = 600):
        """Edit the private message stored under key, or send it when Telegram no longer has it."""
        if self._bot is None or not chat_id or not key:
            return None
        chat_id = int(chat_id)
        key = str(key)
        text = (text or "")[:3500]
        if not text:
            return None
        markup = reply_markup if reply_markup is not None else InlineKeyboardMarkup([])
        existing = self._msgs.get(key)
        msg_id = existing.msg_id if existing and getattr(existing, "chat_id", None) == chat_id else None

        async def _edit():
            return await self._bot.edit_message_text(
                chat_id=chat_id, message_id=msg_id, text=text, reply_markup=markup,
            )

        async def _send():
            return await self._bot.send_message(chat_id=chat_id, text=text, reply_markup=markup)

        sent = None
        if msg_id:
            try:
                sent = await self._telegram(_edit)
            except BaseException as ex:
                if "not modified" in str(ex):
                    existing.updated_at = datetime.datetime.now()
                    existing.ttl_sec = ttl_sec
                    existing.text = text[:50]
                    self._msgs.set(key, existing)
                    return existing
                self._logger.info("private message %s will be sent again: %s", key, ex)
                self._msgs.delete(key)
        if sent is None:
            sent = await self._telegram(_send)
        self._msgs.set(key, _Msg(
            thread_id=0,
            msg_id=sent.message_id,
            ttl_sec=ttl_sec,
            updated_at=datetime.datetime.now(),
            text=text[:50],
            chat_id=chat_id,
        ))
        return sent

    async def dismiss_dm(self, chat_id: int, key: str):
        if not key:
            return
        existing = self._msgs.get(str(key))
        if existing is None:
            return
        await self.delete_msg(
            existing.msg_id,
            existing.thread_id,
            str(key),
            chat_id=getattr(existing, "chat_id", None) or chat_id,
        )

    async def reply_dm(self, chat_id: int, message_id: int, text: str):
        """A private reply attached to one message. Nothing is sent when that message is gone."""
        if self._bot is None or not chat_id or not message_id or not text:
            return None
        return await self._telegram(lambda: self._bot.send_message(
            chat_id=int(chat_id),
            text=text[:3500],
            reply_parameters=ReplyParameters(message_id=int(message_id), allow_sending_without_reply=False),
        ))

    @threaded
    def _start_polling(self):
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    def bot(self) -> Bot:
        return self._bot

    def app(self) -> Application:
        return self._application

    async def send_error(self, text, thread=None):
        text = html.escape(str(text))
        if not any(e in text for e in _ignored_errors):
            return await self.send_msg(text, thread=thread, is_error=True, key=text, parse_mode=ParseMode.HTML)

    async def send_msg(self, text: str, reply_markup=None, thread=None, is_error=False, key=None,
                       ttl_sec=None, parse_mode=ParseMode.MARKDOWN_V2, dedupe: bool = True):
        if self._bot is None or not self.cfg.work_group_chat_id:
            return None

        chat_id = self.cfg.work_group_chat_id
        text = text or ""
        if not isinstance(text, str):
            text = str(text)
        if thread and not isinstance(thread, int):
            thread = self.cfg.work_group_threads.get(thread)
        if is_error:
            text = "🚫 " + text
            ttl_sec = 10
        if not ttl_sec:
            ttl_sec = 60

        if key:
            key = str(key)
        if _sticky_alert_key(key):
            dedupe = False
            if self._msgs.get(key) is None:
                self.restore_keyed_messages(self._keyed_messages)

        text = _prepare_text(text, ttl_sec=ttl_sec)
        if dedupe and self._drop_duplicate(text):
            self._logger.info("drop duplicate telegram message for %s sec", _DUP_SUPPRESS_SEC)
            return None

        async def _idemp_send(_key=None) -> Message:
            if not _key:
                return await self._telegram(lambda: self._bot.send_message(
                    chat_id=chat_id, message_thread_id=thread,
                    reply_markup=reply_markup,
                    text=text, parse_mode=parse_mode,
                ))

            msg_entry: _Msg = self._msgs.get(_key)
            if msg_entry:
                entry_chat = getattr(msg_entry, "chat_id", None)
                wrong_chat = entry_chat is not None and int(entry_chat) != int(chat_id)
                wrong_thread = thread is not None and msg_entry.thread_id is not None and int(msg_entry.thread_id) != int(thread)
                if wrong_chat or wrong_thread:
                    await self.unpin_message(msg_entry.msg_id, chat_id=entry_chat or chat_id)
                    await self.delete_msg(msg_id=msg_entry.msg_id, thread=msg_entry.thread_id, key=_key,
                                          chat_id=entry_chat or chat_id)
                    return await _idemp_send(_key=None)
                try:
                    return await self._telegram(lambda: self._bot.edit_message_text(
                        chat_id=chat_id,
                        message_id=msg_entry.msg_id,
                        text=text,
                        parse_mode=parse_mode,
                        reply_markup=reply_markup,
                    ))
                except BaseException as ex:
                    ex_str = str(ex)
                    same = Message(message_id=msg_entry.msg_id, text=text, reply_markup=reply_markup,
                                   message_thread_id=msg_entry.thread_id or thread, date=msg_entry.updated_at,
                                   chat=Chat(id=chat_id, type=""))
                    if ('not modified' in ex_str) or ('different event loop' in ex_str) or not _message_gone(ex):
                        if 'not modified' not in ex_str and 'different event loop' not in ex_str:
                            self._logger.info("kept telegram message %s: %s", _key, ex)
                        return same
                    await self.delete_msg(msg_id=msg_entry.msg_id, thread=msg_entry.thread_id, key=_key)

            return await _idemp_send(_key=None)

        try:
            m = await _idemp_send(key)
            msg_entry = _Msg(ttl_sec=ttl_sec, msg_id=m.message_id,
                             thread_id=m.message_thread_id or thread, updated_at=datetime.datetime.now(),
                             text=text[:50], chat_id=chat_id)
            if key:
                self._msgs.set(key, value=msg_entry)
                self._remember_sticky(key, chat_id, msg_entry.thread_id, m.message_id)
            return m
        except BaseException as ex:
            self._forget_text(text)
            await self.send_error(ex, thread=thread)

    @threaded
    def _start_processing_msgs(self):

        loop = asyncio.new_event_loop()

        async def delete_all():

            def updater(m):
                m.ttl_sec = 10 * 60

            while True:
                for key, msg in self._msgs.get_all().items():
                    try:
                        if not msg.ttl_sec:
                            self._msgs.update(key, updater)
                        if datetime.datetime.now() - msg.updated_at >= datetime.timedelta(seconds=msg.ttl_sec):
                            await self.delete_msg(
                                msg.msg_id, msg.thread_id, key, chat_id=getattr(msg, "chat_id", None),
                            )
                    except BaseException as ex:
                        print(str(ex))
                        ...
                        # await self.delete_msg(msg.msg_id, msg.thread_id, key)
                        # await self.send_error(ex, thread=msg.thread_id)
                sleep(30)

        loop.run_until_complete(delete_all())

    async def delete_msg(self, msg_id, thread=None, key=None, chat_id=None) -> bool:
        target = chat_id or self.cfg.work_group_chat_id
        if not target:
            return False
        gone = False
        try:
            deleted = await self._telegram(lambda: self._bot.delete_message(
                chat_id=int(target), message_id=msg_id,
            ))
            gone = True
            return deleted
        except BaseException as ex:
            ex_msg = str(ex)
            if _message_gone(ex) or any(word in ex_msg for word in _ignored_messages):
                # "Flood" and similar failures leave the Telegram message in place.
                # Dropping the Redis handle then makes the next alert post a second copy.
                gone = _message_gone(ex) or "not found" in ex_msg.lower() or "be deleted" in ex_msg
                return False
            await self.send_error(ex, thread)
            return False
        finally:
            if gone and key:
                self._msgs.delete(key)
                self._forget_sticky(key)
                print(f"delete msg with={key}")

    async def pin_message(self, message_id: int, chat_id=None) -> bool:
        target = chat_id or self.cfg.work_group_chat_id
        if self._bot is None or not target or not message_id:
            return False
        try:
            await self._telegram(lambda: self._bot.pin_chat_message(
                chat_id=int(target),
                message_id=int(message_id),
                disable_notification=True,
            ))
            return True
        except BaseException as ex:
            self._logger.info("could not pin message %s: %s", message_id, ex)
            return False

    async def unpin_message(self, message_id: int, chat_id=None) -> bool:
        target = chat_id or self.cfg.work_group_chat_id
        if self._bot is None or not target or not message_id:
            return False
        try:
            await self._telegram(lambda: self._bot.unpin_chat_message(
                chat_id=int(target),
                message_id=int(message_id),
            ))
            return True
        except BaseException as ex:
            self._logger.info("could not unpin message %s: %s", message_id, ex)
            return False
