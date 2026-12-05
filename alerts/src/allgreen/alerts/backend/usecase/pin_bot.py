from fastcore.parallel import threaded
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_core_itskovichanton.utils import repeat
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from telegram import Update
from telegram.ext import ContextTypes, filters

from src.allgreen.alerts.backend.apis.adminapi import AdminApi
from src.allgreen.alerts.backend.usecase.telegrambot import TelegramBotClient


def _username(update: Update) -> str:
    user = update.effective_user
    return (user.username or "").strip() if user else ""


@bean
class PinBot:
    tg: TelegramBotClient
    admin: AdminApi
    logger_service: LoggerService

    def init(self, **kwargs):
        self._logger = self.logger_service.get_file_logger("pin-bot")
        self.tg.add_command_handler("start", self.on_start, filters.ChatType.PRIVATE)
        self.tg.add_command_handler("reset_pin", self.reset_pin)
        self.tg.add_message_handler(self.on_private)
        self._daily()

    async def on_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await self._verify(update)

    async def reset_pin(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await self._reset(update)

    async def on_private(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not update.effective_chat or update.effective_chat.type != "private" or not update.message:
            return
        text = (update.message.text or "").strip()
        command = text.split()[0] if text else ""
        if command in ("/reset-pin", "/reset-pin@allgreen"):
            await self._reset(update)
            return
        if command.startswith("/"):
            return
        await self._verify(update)

    async def _verify(self, update: Update):
        username = _username(update)
        if not username:
            await update.message.reply_text("Set a Telegram username, then write to this bot again.")
            return
        try:
            result = self.admin.verify(username, update.effective_chat.id)
        except BaseException:
            self._logger.exception("verify failed")
            await update.message.reply_text("The directory is not reachable right now.")
            return
        if not result or not result.get("ok"):
            await update.message.reply_text(
                "This Telegram account is not registered. Ask an administrator to add your username."
            )
            return
        if result.get("already"):
            await update.message.reply_text("You are already verified. Send /reset_pin for a new PIN.")
            return
        await update.message.reply_text(f"You are verified. Your PIN: {result.get('pin')}")

    async def _reset(self, update: Update):
        username = _username(update)
        if not username or not update.message:
            return
        try:
            result = self.admin.reset_pin(username)
        except BaseException:
            self._logger.exception("reset pin failed")
            await update.message.reply_text("The directory is not reachable right now.")
            return
        if not result or not result.get("ok"):
            await update.message.reply_text(
                "Write any message to this bot first, so it can recognise your account."
            )
            return
        await update.message.reply_text(f"Your new PIN: {result.get('pin')}")

    @threaded
    @repeat(interval=60 * 60)
    def _daily(self):
        try:
            issued = self.admin.daily_pins()
        except BaseException:
            self._logger.exception("daily pins failed")
            return
        for item in issued:
            chat_id = item.get("chat_id")
            pin = item.get("pin")
            if not chat_id or not pin:
                continue
            try:
                self.tg.send_dm_blocking(int(chat_id), f"Your new PIN: {pin}")
            except BaseException:
                self._logger.exception("failed to deliver a PIN to %s", chat_id)
