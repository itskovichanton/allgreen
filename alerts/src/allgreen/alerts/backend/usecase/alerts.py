import base64
import binascii
from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from src.mybootstrap_core_itskovichanton.alerts import AlertService
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.alerts.backend.usecase.duty_cards import DutyCards
from src.allgreen.alerts.backend.usecase.duty_takes import DutyTakes
from src.allgreen.alerts.backend.usecase.telegrambot import TelegramBotClient


class Platform(Enum):
    Telegram = "telegram"


@dataclass
class Alert:
    message: str
    level: int = 1
    subject: str = None
    thread: str = None
    key: str = None
    recipients: list[str] = None
    ttl_sec: int = None


class Alerts(Protocol):

    # noinspection PyPackageRequirements
    async def post(self, a: Alert, platforms: list[Platform] = None):
        ...

    async def dm(self, chat_id: int, text: str, card: dict | None = None, take: dict | None = None):
        ...

    async def dm_document(self, chat_id: int, text: str, filename: str, data_base64: str):
        ...


@bean
class AlertsImpl(Alerts):
    alerts: AlertService
    tg: TelegramBotClient
    duty_cards: DutyCards
    duty_takes: DutyTakes

    async def post(self, a: Alert, platforms: list[Platform] = None):
        if not platforms:
            platforms = [Platform.Telegram]

        for platform in platforms:
            if platform == Platform.Telegram:
                await self._send_by_telegram(a)

    async def _send_by_telegram(self, a: Alert):
        a.message = a.message.strip()
        msg = f"{'❗' * a.level} *{a.subject}*\n"
        if a.message:
            msg += f"\n{a.message}"
        # if a.recipients:
        #     recipients = [f"@{x}" for x in a.recipients]
        #     msg += "\n\nTo:\n" + '\n'.join(recipients)
        await self.tg.send_msg(text=msg, thread=a.thread, key=a.key, ttl_sec=a.ttl_sec)

    async def dm(self, chat_id: int, text: str, card: dict | None = None, take: dict | None = None):
        text = (text or "").strip()
        try:
            chat = int(chat_id)
        except (TypeError, ValueError):
            return {"ok": False}
        if isinstance(card, dict):
            return await self.duty_cards.deliver(chat, text, card)
        if isinstance(take, dict) and self.duty_takes.problem_key(take):
            return await self.duty_takes.send(chat, text, take)
        if not chat or not text:
            return {"ok": False}
        sent = await self.tg.send_dm(chat, text[:3500])
        return {"ok": sent is not None}

    async def dm_document(self, chat_id: int, text: str, filename: str, data_base64: str):
        try:
            chat = int(chat_id)
        except (TypeError, ValueError):
            return {"ok": False, "error": "chat_id is required"}
        try:
            data = base64.b64decode(data_base64 or "", validate=True)
        except (binascii.Error, ValueError):
            return {"ok": False, "error": "document is not valid base64"}
        if not chat or not data:
            return {"ok": False, "error": "chat_id and document are required"}
        try:
            sent = await self.tg.send_document(chat, data, (filename or "").strip() or "document.pdf", text or "")
        except Exception as ex:
            return {"ok": False, "error": str(ex)[:300]}
        if sent is None:
            return {"ok": False, "error": "Telegram bot is not running"}
        return {"ok": True}
