from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from telegram import Update
from telegram.constants import ChatMemberStatus
from telegram.ext import ContextTypes, filters

from src.allgreen.alerts.backend.apis.adminapi import AdminApi
from src.allgreen.alerts.backend.usecase.deploy_control_panel import DeployControlPanel
from src.allgreen.alerts.backend.usecase.telegrambot import TelegramBotClient

_ADMIN = {ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER}


def _claim_text(reason: str) -> str:
    if reason == "unverified":
        return "Write any message to this bot in a private chat first. Your username must be on your user."
    if reason == "unknown":
        return "This Telegram account is not registered. Ask an administrator to add your username."
    if reason == "expired":
        return "That code has expired. Generate a new one in Settings → Telegram."
    return "That code is not valid. Generate a new one in Settings → Telegram."


def _username(update: Update) -> str:
    user = update.effective_user
    return (user.username or "").strip() if user else ""


def _thread_id(message) -> int | None:
    if message is None:
        return None
    if message.message_thread_id:
        return int(message.message_thread_id)
    if message.forum_topic_created and message.message_id:
        return int(message.message_id)
    return None


@bean
class ForumBinding:
    tg: TelegramBotClient
    admin: AdminApi
    panel: DeployControlPanel
    logger_service: LoggerService

    def init(self, **kwargs):
        self._logger = self.logger_service.get_file_logger("forum-binding")
        group = filters.ChatType.GROUPS | filters.ChatType.SUPERGROUP
        self.tg.add_command_handler("claim", self.claim, group)
        self.tg.add_command_handler("claim", self.claim_private, filters.ChatType.PRIVATE)
        topic_events = filters.StatusUpdate.FORUM_TOPIC_CREATED | filters.StatusUpdate.FORUM_TOPIC_EDITED
        self.tg.add_status_handler(topic_events, self.on_topic)

    async def claim_private(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not update.message:
            return
        bot = (context.bot.username or "").strip()
        sample = f"/claim@{bot} <code>" if bot else "/claim@ThisBot <code>"
        await update.message.reply_text(
            f"Claim in the forum group, and address this bot by name so other Allgreen bots stay quiet.\n{sample}"
        )

    async def claim(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        message = update.message
        if message is None or update.effective_chat is None:
            return
        chat = update.effective_chat
        thread_id = message.message_thread_id
        bot = (context.bot.username or "").strip().lstrip("@")
        first = ((message.text or message.caption or "").split() or [""])[0]
        # Several Allgreen installs may share one group. Bare /claim goes to every bot —
        # only /claim@ThisBot binds this install.
        if "@" not in first:
            if bot:
                await self._say(
                    context, chat.id, thread_id,
                    f"Address this bot explicitly:\n/claim@{bot} <code>\n"
                    f"(from Settings → Telegram on this Allgreen)",
                )
            return
        mentioned = first.split("@", 1)[1].strip()
        if not bot or mentioned.lower() != bot.lower():
            return
        self._logger.info("claim in chat %s thread %s from %s for @%s", chat.id, thread_id, _username(update), bot)
        code = " ".join(context.args or []).strip()
        if not code:
            await self._say(
                context, chat.id, thread_id,
                f"Send the code from Settings → Telegram:\n/claim@{bot} <code>",
            )
            return
        if not chat.is_forum:
            await self._say(context, chat.id, thread_id, "Turn on topics in this group first. The panel posts into topics.")
            return
        username = _username(update)
        if not username:
            await self._say(context, chat.id, thread_id, "Set a Telegram username, then send /claim again.")
            return
        try:
            member = await context.bot.get_chat_member(chat.id, update.effective_user.id)
        except BaseException:
            self._logger.exception("chat member lookup failed")
            await self._say(context, chat.id, thread_id, "The bot could not check that you administer this group.")
            return
        if member.status not in _ADMIN:
            await self._say(context, chat.id, thread_id, "Only a group admin can bind this group.")
            return
        try:
            result = self.admin.claim_group(code, chat.id, chat.title or "", username)
        except BaseException:
            self._logger.exception("claim failed")
            await self._say(context, chat.id, thread_id, "The directory is not reachable right now.")
            return
        if not result or not result.get("ok"):
            await self._say(context, chat.id, thread_id, _claim_text((result or {}).get("reason")))
            return
        self.tg.set_work_group(result.get("chat_id"), result.get("topics") or {}, {})
        codes = result.get("categories") or []
        listed = ", ".join(codes) if codes else "none yet"
        await self._say(
            context, chat.id, thread_id,
            f"@{bot} is bound to this group as the control panel. "
            f"Name each topic exactly as a category code ({listed}). "
            "Creating or renaming a topic binds it.",
        )
        await self._delete_command(message)

    async def on_topic(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        message = update.message
        chat = update.effective_chat
        if message is None or chat is None or chat.id != self.tg.work_chat_id():
            return
        created = message.forum_topic_created
        edited = message.forum_topic_edited
        title = created.name if created is not None else (edited.name if edited is not None else None)
        if title is None:
            return
        thread_id = _thread_id(message)
        if not thread_id:
            return
        try:
            result = self.admin.sync_topic(chat.id, thread_id, title)
        except BaseException:
            self._logger.exception("topic sync failed")
            return
        if not result or not result.get("ok"):
            return
        self.tg.set_work_group(chat.id, result.get("topics") or {}, result.get("panels") or {})
        removed = result.get("removed")
        if removed:
            key = f"control-panel:{removed}"
            stored = self.tg.stored_message(key)
            if stored:
                await self.tg.unpin_message(stored[0], chat_id=chat.id)
                await self.tg.delete_msg(stored[0], thread=stored[1], key=key, chat_id=chat.id)
        bound = result.get("bound")
        if bound:
            await message.reply_text(f"This topic is {bound}.")
            await self.panel.refresh_category(bound)
            return
        codes = result.get("categories") or []
        listed = ", ".join(codes) if codes else "there are no category codes yet"
        await message.reply_text(
            f"“{title.strip()}” is not a category code. The title must match exactly. Codes: {listed}."
        )

    async def _say(self, context, chat_id: int, thread_id, text: str):
        try:
            await context.bot.send_message(chat_id=chat_id, text=text, message_thread_id=thread_id)
            return
        except BaseException:
            self._logger.exception("send in topic failed chat=%s thread=%s", chat_id, thread_id)
        try:
            await context.bot.send_message(chat_id=chat_id, text=text)
        except BaseException:
            self._logger.exception("send in group failed chat=%s — is the bot allowed to post?", chat_id)

    async def _delete_command(self, message):
        try:
            await message.delete()
        except BaseException:
            self._logger.info("the claim message was left in the chat")
