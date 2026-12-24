import datetime

from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_core_itskovichanton.redis_service import RedisService
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from src.allgreen.alerts.backend.apis.adminapi import AdminApi
from src.allgreen.alerts.backend.usecase.duty_takes import DutyTakes
from src.allgreen.alerts.backend.usecase.telegrambot import TelegramBotClient

_QUIET_SEC = 10 * 60


def render_card(card: dict) -> str:
    header = str(card.get("header") or "").strip()
    parts = []
    for item in card.get("sections") or []:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        if text:
            parts.append(text)
    if header and parts:
        return header + "\n\n" + "\n\n".join(parts)
    return header or "\n\n".join(parts)


@bean
class DutyCards:
    """One private message per topic. The same topic is edited; ten quiet minutes delete it."""

    tg: TelegramBotClient
    admin: AdminApi
    takes: DutyTakes
    redis_service: RedisService
    logger_service: LoggerService

    def init(self, **kwargs):
        self._logger = self.logger_service.get_file_logger("duty-cards")
        keep = lambda _vc, value: value
        self._cards = self.redis_service.make_map(
            value_class=dict, hname="tg_duty_cards", deserializer=keep,
        )
        self._snoozes = self.redis_service.make_map(
            value_class=dict, hname="tg_duty_snooze", deserializer=keep,
        )
        self.tg.add_private_callback(self._on_button)

    async def deliver(self, chat_id: int, text: str, card: dict) -> dict:
        if not isinstance(card, dict):
            return {"ok": False}
        try:
            chat_id = int(chat_id)
        except (TypeError, ValueError):
            return {"ok": False}
        slot = str(card.get("key") or "").strip()
        if chat_id <= 0 or not slot:
            return {"ok": False}
        prefix = f"duty:{chat_id}:{slot}"
        if card.get("dismiss"):
            await self._drop_except(chat_id, prefix, set())
            return {"ok": True}
        if self._snoozes.get(prefix):
            return {"ok": True, "snoozed": True}
        stored = self._stored(card, slot)
        sections = stored["sections"]
        if not sections:
            shown = stored["header"] or str(text or "").strip()
            if not shown:
                await self._drop_except(chat_id, prefix, set())
                return {"ok": False}
            full = f"{prefix}:status"
            sent = await self.tg.upsert_dm(chat_id, shown[:3500], full, None, _QUIET_SEC)
            if sent is None:
                return {"ok": False}
            self._cards.set(full, stored)
            await self._drop_except(chat_id, prefix, {full})
            return {"ok": True}
        keep = set()
        sent_any = False
        for section in sections:
            section_id = str(section.get("id") or "").strip() or "check"
            full = f"{prefix}:{section_id}"
            if self._snoozes.get(full):
                continue
            keep.add(full)
            one = dict(stored)
            one["sections"] = [section]
            shown = render_card(one)
            if not shown:
                continue
            sent = await self.tg.upsert_dm(
                chat_id, shown[:3500], full, self._keyboard(chat_id, full, one), _QUIET_SEC,
            )
            if sent is None:
                continue
            self._cards.set(full, one)
            problem = self._problem_key(one)
            if problem:
                self.takes.remember(problem, one["take"], chat_id, sent)
            sent_any = True
        await self._drop_except(chat_id, prefix, keep)
        return {"ok": sent_any or not keep}

    async def _on_button(self, update, context, value: dict):
        value = value or {}
        if value.get("action") not in ("duty_disable", "duty_snooze"):
            return False
        query = update.callback_query if update is not None else None
        note = ""
        try:
            note = await self._handle(update, value)
        except Exception:
            self._logger.exception("duty button")
            note = "Could not do that"
        if query is not None:
            try:
                await query.answer(note or "")
            except Exception:
                self._logger.exception("duty button answer")
        return True

    async def _handle(self, update, value: dict) -> str:
        action = value.get("action")
        if action not in ("duty_disable", "duty_snooze"):
            return ""
        chat = update.effective_chat if update is not None else None
        chat_id = getattr(chat, "id", None)
        full = str(value.get("key") or "")
        try:
            owner = int(value.get("chat_id") or 0)
            chat_id = int(chat_id)
        except (TypeError, ValueError):
            return "This button is not yours"
        if owner != chat_id or not full.startswith(f"duty:{chat_id}:"):
            return "This button is not yours"
        if action == "duty_snooze":
            return await self._snooze(chat_id, full)
        return await self._disable(chat_id, full, str(value.get("section") or ""))

    async def _snooze(self, chat_id: int, full: str) -> str:
        self._snoozes.delete(full)
        until = datetime.datetime.now() + datetime.timedelta(seconds=_QUIET_SEC)
        self._snoozes.set(full, {"until": until.strftime("%H:%M")}, ttl=_QUIET_SEC)
        await self._drop(chat_id, full)
        return "Snoozed for 10 min"

    async def _drop(self, chat_id: int, full: str):
        problem = self._problem_key(self._cards.get(full) or {})
        if problem:
            self.takes.forget(problem, chat_id)
        self._cards.delete(full)
        await self.tg.dismiss_dm(chat_id, full)

    def _problem_key(self, card: dict) -> str:
        """One health problem across every officer's copy: the take key plus the section."""
        base = self.takes.problem_key(card.get("take")) if isinstance(card, dict) else ""
        sections = [item for item in card.get("sections") or [] if isinstance(item, dict)] if base else []
        if not base or not sections:
            return ""
        return f"{base}:{str(sections[0].get('id') or '').strip() or 'check'}"

    async def _disable(self, chat_id: int, full: str, section_id: str) -> str:
        card = self._cards.get(full) or {}
        sections = [item for item in card.get("sections") or [] if isinstance(item, dict)]
        chosen = next((item for item in sections if str(item.get("id") or "") == section_id), None)
        if chosen is None and len(sections) == 1:
            chosen = sections[0]
        if chosen is None:
            await self._drop(chat_id, full)
            return "Already gone"
        checkers = [str(item).strip() for item in chosen.get("checkers") or [] if str(item).strip()]
        service = str(card.get("service") or "").strip()
        unit = str(card.get("unit") or "").strip()
        category = str(card.get("category") or "").strip()
        if not checkers or not service or not unit:
            return "Could not disable this"
        if not all(self.admin.mute_check(service, unit, category, checker) for checker in checkers):
            return "Could not disable this"
        await self._drop(chat_id, full)
        return "Disabled"

    async def _drop_except(self, chat_id: int, prefix: str, keep: set):
        """Remove topic messages this report no longer mentions, including an older combined card."""
        for key in self._cards.get_keys():
            if key != prefix and not str(key).startswith(prefix + ":"):
                continue
            if key in keep:
                continue
            await self._drop(chat_id, key)

    def _keyboard(self, chat_id: int, full: str, card: dict):
        rows = []
        problem = self._problem_key(card)
        if problem:
            rows.append([self.takes.button(chat_id, problem)])
        service = str(card.get("service") or "").strip()
        unit = str(card.get("unit") or "").strip()
        sections = [item for item in card.get("sections") or [] if isinstance(item, dict)][:1]
        for section in sections:
            checkers = [str(item).strip() for item in section.get("checkers") or [] if str(item).strip()]
            section_id = str(section.get("id") or "").strip()
            if not service or not unit or not checkers or not section_id:
                continue
            rows.append([InlineKeyboardButton(
                str(section.get("label") or "Disable")[:40],
                callback_data=self.tg.register_callback_data(
                    action="duty_disable",
                    key=full,
                    chat_id=int(chat_id),
                    section=section_id,
                ),
            )])
        rows.append([InlineKeyboardButton(
            "Snooze 10 min",
            callback_data=self.tg.register_callback_data(
                action="duty_snooze",
                key=full,
                chat_id=int(chat_id),
            ),
        )])
        return InlineKeyboardMarkup(rows)

    @staticmethod
    def _stored(card: dict, slot: str) -> dict:
        sections = []
        for item in card.get("sections") or []:
            if not isinstance(item, dict):
                continue
            text = str(item.get("text") or "").strip()
            if not text:
                continue
            checkers = [str(checker).strip() for checker in item.get("checkers") or [] if str(checker).strip()]
            sections.append({
                "id": str(item.get("id") or "").strip(),
                "label": str(item.get("label") or "Disable").strip() or "Disable",
                "checkers": checkers,
                "text": text,
            })
        header = str(card.get("header") or "").strip()
        if not header and not sections:
            header = str(card.get("text") or "").strip()
        stored = {
            "header": header,
            "sections": sections,
            "service": str(card.get("service") or "").strip(),
            "unit": str(card.get("unit") or "").strip(),
            "category": str(card.get("category") or "").strip(),
            "key": slot,
        }
        take = card.get("take")
        if isinstance(take, dict) and str(take.get("key") or "").strip():
            stored["take"] = dict(take)
        return stored
