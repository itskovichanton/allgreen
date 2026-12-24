import re

from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_core_itskovichanton.redis_service import RedisService
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes, filters

from src.allgreen.alerts.backend.apis.adminapi import AdminApi
from src.allgreen.alerts.backend.usecase.duty_takes import TAKE_ACTION
from src.allgreen.alerts.backend.usecase.telegrambot import TelegramBotClient

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_CHECK_LABELS = {
    "_important_moments": "Important moments",
    "loggers": "Idle loggers",
    "_logger_idle": "Idle loggers",
    "_db_stats_warning": "DB",
    "_check_db": "DB",
    "_server_stats_warning": "HTTP responses",
    "_server_stats": "HTTP responses",
    "_outcoming_requests_stats_warning": "Outgoing HTTP requests",
    "_outcoming_requests_stats": "Outgoing HTTP requests",
    "_check_redis": "Redis",
    "_cert_expiration": "Certificate expiration",
}
_OWNED = {"duty_leave", "duty_unmute", "duty_unsnooze"}
_CARD_ACTIONS = {"duty_disable", "duty_snooze", TAKE_ACTION}


def _username(update: Update) -> str:
    user = update.effective_user if update is not None else None
    return (user.username or "").strip() if user else ""


def _check_label(checker: str) -> str:
    name = str(checker or "").strip()
    if name in _CHECK_LABELS:
        return _CHECK_LABELS[name]
    if name.startswith("_logger_idle"):
        return "Idle loggers"
    plain = name.lstrip("_").replace("_", " ")
    return plain[:1].upper() + plain[1:] if plain else "Check"


def _since(stamp: str) -> str:
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})[ T](\d{2}:\d{2})", str(stamp or ""))
    if not match:
        return str(stamp or "").strip()
    month = int(match.group(2))
    if month < 1 or month > 12:
        return str(stamp).strip()
    return f"{int(match.group(3))} {_MONTHS[month - 1]} {match.group(4)}"


def _keys(duty: dict) -> set[str]:
    values = [
        duty.get("name"), duty.get("deploy_name"), duty.get("title"),
        duty.get("label"), duty.get("id"),
    ]
    return {str(item).strip().lower() for item in values if str(item or "").strip()}


def _match(duties: list, query: str):
    wanted = query.strip().lower()
    if not wanted:
        return []
    return [item for item in duties if wanted in _keys(item)]


def _snooze_parts(key: str, chat_id: int):
    prefix = f"duty:{chat_id}:"
    if not str(key).startswith(prefix):
        return None
    rest = str(key)[len(prefix):]
    ip, sep, tail = rest.partition(":")
    if not sep or not tail:
        return None
    deploy, sep, section = tail.rpartition(":")
    if not sep:
        deploy, section = tail, ""
    if section in ("", "status"):
        return None
    return {"ip": ip, "deploy": deploy, "section": section, "key": key}


@bean
class DutyCommands:
    tg: TelegramBotClient
    admin: AdminApi
    redis_service: RedisService
    logger_service: LoggerService

    def init(self, **kwargs):
        self._logger = self.logger_service.get_file_logger("duty-commands")
        self._snoozes = self.redis_service.make_map(
            value_class=dict, hname="tg_duty_snooze", deserializer=lambda _vc, value: value,
        )
        self.tg.add_command_handler("duty", self.duty, filters.ChatType.PRIVATE, group=-1)
        self.tg.add_command_handler("muted", self.muted, filters.ChatType.PRIVATE, group=-1)
        self.tg.add_command_handler("leave", self.leave, filters.ChatType.PRIVATE, group=-1)
        self.tg.add_private_callback(self._on_button)

    async def duty(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        snapshot = self._snapshot(update)
        if isinstance(snapshot, str):
            await update.message.reply_text(snapshot)
            return
        await update.message.reply_text(_duty_text(snapshot))

    async def muted(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await self._send_muted(update.message, update)

    async def leave(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        snapshot = self._snapshot(update)
        if isinstance(snapshot, str):
            await update.message.reply_text(snapshot)
            return
        duties = snapshot.get("duties") or []
        query = " ".join(getattr(context, "args", None) or []).strip()
        if not query:
            await update.message.reply_text(_leave_help(duties))
            return
        found = _match(duties, query)
        if not found:
            await update.message.reply_text("You are not on duty for that.\n/duty lists what you cover.")
            return
        if len(found) > 1:
            lines = ["Which one?", ""]
            lines.extend(f"• {item.get('label') or item.get('id')}" for item in found)
            await update.message.reply_text("\n".join(lines))
            return
        duty = found[0]
        label = duty.get("label") or duty.get("id")
        chat_id = update.effective_chat.id
        markup = InlineKeyboardMarkup([[InlineKeyboardButton(
            "Leave",
            callback_data=self.tg.register_callback_data(
                action="duty_leave",
                chat_id=int(chat_id),
                kind=str(duty.get("kind") or ""),
                ref=str(duty.get("id") or ""),
            ),
        )]])
        await update.message.reply_text(f"Leave duty for {label}?", reply_markup=markup)

    async def _on_button(self, update, context, value: dict):
        value = value or {}
        action = value.get("action")
        query = update.callback_query if update is not None else None
        if action not in _OWNED:
            if query is None or action in _CARD_ACTIONS:
                return False
            try:
                await query.answer()
            except Exception:
                self._logger.exception("duty command answer")
            return True
        note = ""
        try:
            note = await self._handle(update, value)
        except Exception:
            self._logger.exception("duty command")
            note = "Could not do that"
        if query is not None:
            try:
                await query.answer(note or "")
            except Exception:
                self._logger.exception("duty command answer")
        return True

    async def _handle(self, update, value: dict) -> str:
        chat = update.effective_chat if update is not None else None
        try:
            chat_id = int(getattr(chat, "id", 0) or 0)
            owner = int(value.get("chat_id") or 0)
        except (TypeError, ValueError):
            return "This button is not yours"
        if owner != chat_id or chat_id <= 0:
            return "This button is not yours"
        username = _username(update)
        if not username:
            return "Set a Telegram username first"
        action = value.get("action")
        if action == "duty_leave":
            return await self._leave(update, username, value)
        if action == "duty_unmute":
            return await self._unmute(update, username, value)
        if action == "duty_unsnooze":
            return await self._unsnooze(update, chat_id, str(value.get("key") or ""))
        return ""

    async def _leave(self, update, username: str, value: dict) -> str:
        try:
            result = self.admin.leave_duty(username, str(value.get("kind") or ""), str(value.get("ref") or ""))
        except Exception:
            self._logger.exception("leave duty")
            return "The directory is not reachable right now"
        if not result.get("ok"):
            if result.get("reason") == "unverified":
                return "This Telegram account is not registered"
            return "You are not on duty for that"
        label = result.get("label") or "that duty"
        await self._edit(update, f"You are no longer on duty for {label}.\nYou left this duty.")
        return "Left"

    async def _unmute(self, update, username: str, value: dict) -> str:
        try:
            result = self.admin.unmute_check(
                username,
                str(value.get("service") or ""),
                str(value.get("unit") or ""),
                str(value.get("category") or ""),
                str(value.get("checker") or ""),
            )
        except Exception:
            self._logger.exception("enable check")
            return "The directory is not reachable right now"
        if not result.get("ok"):
            if result.get("reason") == "duty":
                return "You are not on duty for that service"
            return "Could not enable this"
        await self._send_muted(update.effective_message, update, edit=True)
        return "Enabled"

    async def _unsnooze(self, update, chat_id: int, key: str) -> str:
        if not key.startswith(f"duty:{chat_id}:"):
            return "This button is not yours"
        self._snoozes.delete(key)
        await self._send_muted(update.effective_message, update, edit=True)
        return "Snooze ended"

    async def _send_muted(self, message, update: Update, edit: bool = False):
        if message is None:
            return
        snapshot = self._snapshot(update)
        if isinstance(snapshot, str):
            await self._show(message, snapshot, None, edit)
            return
        text, markup = _muted_view(
            snapshot,
            self._own_snoozes(update.effective_chat.id),
            lambda payload: self.tg.register_callback_data(**payload),
            int(update.effective_chat.id),
        )
        await self._show(message, text, markup, edit)

    def _snapshot(self, update: Update):
        username = _username(update)
        if not username:
            return "Set a Telegram username, then try again."
        try:
            result = self.admin.officer(username)
        except Exception:
            self._logger.exception("officer snapshot")
            return "The directory is not reachable right now."
        if not result.get("ok"):
            return "This Telegram account is not registered. Ask an administrator to add your username."
        return result

    def _own_snoozes(self, chat_id: int) -> list[dict]:
        prefix = f"duty:{int(chat_id)}:"
        found = []
        try:
            keys = self._snoozes.get_keys()
        except Exception:
            self._logger.exception("could not read snoozes")
            return found
        for key in keys:
            if not str(key).startswith(prefix):
                continue
            parts = _snooze_parts(key, int(chat_id))
            if parts is None:
                continue
            value = self._snoozes.get(key) or {}
            parts["until"] = str(value.get("until") or "").strip() if isinstance(value, dict) else ""
            found.append(parts)
        return found

    @staticmethod
    async def _show(message, text: str, markup, edit: bool):
        if edit:
            await message.edit_text(text, reply_markup=markup or InlineKeyboardMarkup([]))
            return
        await message.reply_text(text, reply_markup=markup)

    async def _edit(self, update, text: str):
        message = update.effective_message if update is not None else None
        if message is None:
            return
        await message.edit_text(text, reply_markup=InlineKeyboardMarkup([]))


def _duty_text(snapshot: dict) -> str:
    duties = snapshot.get("duties") or []
    if not duties:
        return "You are not on duty."
    lines = ["You are on duty for:", ""]
    for item in duties:
        label = item.get("label") or item.get("id") or "duty"
        role = "primary" if item.get("role") == "primary" else "backup"
        since = _since(item.get("since"))
        if since:
            lines.append(f"• {label} — {role} — since {since}")
        else:
            lines.append(f"• {label} — {role}")
    lines.append("")
    lines.append("Leave one with /leave and its name.")
    return "\n".join(lines)


def _leave_help(duties: list) -> str:
    if not duties:
        return "You are not on duty."
    lines = ["You are on duty for:", ""]
    lines.extend(f"• {item.get('label') or item.get('id')}" for item in duties)
    lines.append("")
    lines.append("Leave one with /leave and its name.")
    return "\n".join(lines)


def _muted_view(snapshot: dict, snoozes: list[dict], register, chat_id: int):
    lines = []
    rows = []
    mutes = snapshot.get("mutes") or []
    if mutes:
        lines.append("Off until you enable them:")
        lines.append("")
    for index, item in enumerate(mutes[:20]):
        label = _mute_line(item)
        lines.append(f"• {label}")
        rows.append([InlineKeyboardButton(
            f"Enable {_check_label(item.get('checker'))}"[:40],
            callback_data=register({
                "action": "duty_unmute",
                "chat_id": chat_id,
                "service": item.get("service") or "",
                "unit": item.get("unit") or "",
                "category": item.get("category") or "",
                "checker": item.get("checker") or "",
            }),
        )])
        if index == 19 and len(mutes) > 20:
            lines.append(f"• {len(mutes) - 20} more")
    if snoozes:
        if lines:
            lines.append("")
        lines.append("Snoozed:")
        lines.append("")
    for item in snoozes[:20]:
        until = f"until {item['until']}" if item.get("until") else "for a few minutes"
        lines.append(f"• {_check_label(item.get('section'))} — {item.get('deploy') or item.get('ip')} — {until}")
        rows.append([InlineKeyboardButton(
            f"End snooze {_check_label(item.get('section'))}"[:40],
            callback_data=register({
                "action": "duty_unsnooze",
                "chat_id": chat_id,
                "key": item.get("key") or "",
            }),
        )])
    if snapshot.get("mutes_error"):
        if lines:
            lines.append("")
        lines.append("Some health mutes could not be loaded.")
    if not lines:
        return "Nothing is silenced.", None
    return "\n".join(lines), InlineKeyboardMarkup(rows) if rows else None


def _mute_line(item: dict) -> str:
    check = _check_label(item.get("checker"))
    service = str(item.get("service") or "").strip()
    unit = str(item.get("unit") or "").strip().removesuffix(".service")
    if unit and unit.lower() != service.lower():
        return f"{check} — {service} — {unit}"
    return f"{check} — {service}" if service else check
