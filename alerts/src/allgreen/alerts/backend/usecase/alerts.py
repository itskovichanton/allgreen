from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from src.mybootstrap_core_itskovichanton.alerts import AlertService
from src.mybootstrap_ioc_itskovichanton.ioc import bean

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

    async def dm(self, chat_id: int, text: str):
        ...


@bean
class AlertsImpl(Alerts):
    alerts: AlertService
    tg: TelegramBotClient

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

    async def dm(self, chat_id: int, text: str):
        text = (text or "").strip()
        if not chat_id or not text:
            return {"ok": False}
        try:
            chat = int(chat_id)
        except (TypeError, ValueError):
            return {"ok": False}
        sent = await self.tg.send_dm(chat, text[:3500])
        return {"ok": sent is not None}
