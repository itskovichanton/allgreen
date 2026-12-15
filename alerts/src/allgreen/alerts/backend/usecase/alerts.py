from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from src.mybootstrap_core_itskovichanton.alerts import AlertService
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.alerts.backend.usecase.duty_cards import DutyCards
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

    async def dm(self, chat_id: int, text: str, card: dict | None = None):
        ...


@bean
class AlertsImpl(Alerts):
    alerts: AlertService
    tg: TelegramBotClient
    duty_cards: DutyCards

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

    async def dm(self, chat_id: int, text: str, card: dict | None = None):
        text = (text or "").strip()
        try:
            chat = int(chat_id)
        except (TypeError, ValueError):
            return {"ok": False}
        if isinstance(card, dict):
            return await self.duty_cards.deliver(chat, text, card)
        if not chat or not text:
            return {"ok": False}
        sent = await self.tg.send_dm(chat, text[:3500])
        return {"ok": sent is not None}
