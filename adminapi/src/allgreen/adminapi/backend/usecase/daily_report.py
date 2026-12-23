"""Daily checklist report: Settings → Reports, the minute scheduler, and delivery by mail and Telegram."""

import datetime
import json
import threading
import zlib
from typing import Protocol

from fastcore.parallel import threaded
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_core_itskovichanton.utils import repeat
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException
from src.mybootstrap_pyauth_itskovichanton.entities import Session

from src.allgreen.adminapi.backend.apis.alerts_api import AlertsApi
from src.allgreen.adminapi.backend.apis.service_api import ServiceApi
from src.allgreen.adminapi.backend.repo.schema import UserM, database
from src.allgreen.adminapi.backend.usecase.daily_report_content import (
    FORMAT_LABELS,
    FORMAT_MIME,
    due_slot,
    email_html,
    email_subject,
    email_text,
    format_send_time,
    iso_z,
    parse_formats,
    parse_iso,
    parse_sections,
    parse_send_time,
    report_filename,
    slot_key,
    stored_formats,
    stored_sections,
    telegram_caption,
)
from src.allgreen.adminapi.backend.usecase.daily_report_html import render_html
from src.allgreen.adminapi.backend.usecase.daily_report_pdf import render_pdf
from src.allgreen.adminapi.backend.usecase.system_settings import (
    SystemSettingsUseCase,
    _get,
    _put,
    send_mail_with_attachment,
    smtp_ready,
)
from src.allgreen.greeny import GREENY_USERNAME

_SEND_TIME = "reports.send_time_utc"
_RECIPIENTS = "reports.recipient_ids"
_ENABLED = "reports.enabled"
_FORMATS = "reports.formats"
_SECTIONS = "reports.sections"
_LAST_SLOT = "reports.last_sent_slot"
_LAST_SENT_AT = "reports.last_sent_at"
_LAST_ERROR = "reports.last_error"
_SLOT_LOCK = zlib.crc32(b"reports:daily") % (2 ** 31)


class DailyReportUseCase(Protocol):

    def get_settings(self, session: Session) -> dict:
        ...

    def save_settings(self, session: Session, body: dict) -> dict:
        ...

    def send_now(self, session: Session) -> dict:
        ...

    def tick(self, now: datetime.datetime | None = None) -> dict | None:
        """Send today's slot when it is due. Called by the scheduler about once a minute."""
        ...


def _utc_now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None, microsecond=0)


def _recipient_ids() -> list[int]:
    try:
        loaded = json.loads(_get(_RECIPIENTS) or "[]")
    except json.JSONDecodeError:
        return []
    if not isinstance(loaded, list):
        return []
    ids = []
    for item in loaded:
        try:
            value = int(item)
        except (TypeError, ValueError):
            continue
        if value not in ids:
            ids.append(value)
    return ids


def _send_clock() -> tuple[int, int] | None:
    try:
        return parse_send_time(_get(_SEND_TIME))
    except CoreException:
        return None


def _active_users(ids: list[int]) -> list[UserM]:
    if not ids:
        return []
    return list(
        UserM.select()
        .where((UserM.id << ids) & UserM.deleted_at.is_null() & (UserM.username != GREENY_USERNAME))
        .order_by(UserM.id)
    )


def _public() -> dict:
    last_sent = parse_iso(_get(_LAST_SENT_AT))
    return {
        "send_time_utc": format_send_time(_send_clock()),
        "recipient_ids": _recipient_ids(),
        "enabled": _get(_ENABLED) == "true",
        "formats": stored_formats(_get(_FORMATS)),
        "sections": stored_sections(_get(_SECTIONS)),
        "last_sent_at": iso_z(last_sent) if last_sent else None,
        "last_error": _get(_LAST_ERROR),
    }


def _error_text(ex: BaseException) -> str:
    message = getattr(ex, "message", None) or str(ex) or ex.__class__.__name__
    return str(message)[:300]


def _person(user: UserM) -> str:
    return (user.name or "").strip() or user.username


def _summary(failed: list[dict]) -> str:
    parts = []
    for item in failed:
        who = item.get("name")
        prefix = f"{who} ({item['channel']})" if who else item["channel"]
        parts.append(f"{prefix}: {item['error']}")
    return "; ".join(parts)[:1000]


@bean
class DailyReportUseCaseImpl(DailyReportUseCase):
    system_settings_uc: SystemSettingsUseCase
    service_api: ServiceApi
    alerts_api: AlertsApi
    logger_service: LoggerService

    def init(self, **kwargs):
        self._logger = self.logger_service.get_file_logger("daily-report")
        self._sending = threading.Lock()

    def get_settings(self, session: Session) -> dict:
        self.system_settings_uc.require_editor(session)
        return _public()

    def save_settings(self, session: Session, body: dict) -> dict:
        self.system_settings_uc.require_editor(session)
        body = body if isinstance(body, dict) else {}
        clock = parse_send_time(body.get("send_time_utc"))
        ids = self._validated_ids(body.get("recipient_ids"))
        formats = parse_formats(body["formats"]) if "formats" in body else stored_formats(_get(_FORMATS))
        sections = parse_sections(body["sections"]) if "sections" in body else stored_sections(_get(_SECTIONS))
        enabled = body.get("enabled") is True or str(body.get("enabled")).lower() == "true"
        if enabled and clock is None:
            raise CoreException(message="Set a UTC send time before turning the daily report on")
        if enabled and not ids:
            raise CoreException(message="Choose at least one report recipient")
        turned_on = enabled and _get(_ENABLED) != "true"
        if clock is not None and (clock != _send_clock() or turned_on):
            now = _utc_now()
            if now >= now.replace(hour=clock[0], minute=clock[1], second=0):
                # A time already behind us today starts tomorrow; otherwise the
                # catch-up rule in due_slot would send the moment this is saved.
                _put(_LAST_SLOT, slot_key(now, clock))
        _put(_SEND_TIME, format_send_time(clock))
        _put(_RECIPIENTS, json.dumps(ids))
        _put(_ENABLED, "true" if enabled else "false")
        _put(_FORMATS, json.dumps(formats))
        _put(_SECTIONS, json.dumps(sections))
        return _public()

    def send_now(self, session: Session) -> dict:
        self.system_settings_uc.require_editor(session)
        users = _active_users(_recipient_ids())
        if not users:
            raise CoreException(message="Choose at least one report recipient and save the settings")
        try:
            return self._deliver(_utc_now(), users)
        except CoreException as ex:
            _put(_LAST_ERROR, _error_text(ex))
            raise
        except Exception as ex:
            _put(_LAST_ERROR, _error_text(ex))
            raise CoreException(message=_error_text(ex))

    def tick(self, now: datetime.datetime | None = None) -> dict | None:
        now = now or _utc_now()
        if _get(_ENABLED) != "true":
            return None
        ids = _recipient_ids()
        slot = due_slot(now, _send_clock(), _get(_LAST_SLOT))
        if not ids or slot is None or not self._claim(slot):
            return None
        users = _active_users(ids)
        if not users:
            _put(_LAST_ERROR, "None of the selected recipients is an active user")
            return None
        try:
            return self._deliver(now, users)
        except (CoreException, Exception) as ex:
            self._logger.exception("daily report for slot %s failed", slot)
            _put(_LAST_ERROR, _error_text(ex))
            return None

    def _claim(self, slot: str) -> bool:
        """Mark the slot as sent before sending, so a restart or a second replica cannot send it again."""
        with database.atomic():
            database.execute_sql("SELECT pg_advisory_xact_lock(%s)", (_SLOT_LOCK,))
            if _get(_LAST_SLOT) == slot:
                return False
            _put(_LAST_SLOT, slot)
        return True

    def _validated_ids(self, raw) -> list[int]:
        if raw is None:
            raw = []
        if not isinstance(raw, list):
            raise CoreException(message="recipient_ids must be a list of user ids")
        ids = []
        for item in raw:
            try:
                value = int(item)
            except (TypeError, ValueError):
                raise CoreException(message="recipient_ids must be a list of user ids")
            if value not in ids:
                ids.append(value)
        found = {user.id for user in _active_users(ids)}
        missing = [value for value in ids if value not in found]
        if missing:
            raise CoreException(message=f"These users do not exist or cannot receive reports: "
                                        f"{', '.join(str(value) for value in missing)}")
        return ids

    def _deliver(self, started_at: datetime.datetime, users: list[UserM]) -> dict:
        """Window is [started_at - 24h, started_at). One failed recipient does not stop the rest."""
        with self._sending:
            report = self.service_api.checklist_window(iso_z(started_at))
            health = self.service_api.health_window(iso_z(started_at))
            report = {**report, "health": health.get("rows") or []}
            window_end = parse_iso(report.get("window_end")) or started_at
            formats = stored_formats(_get(_FORMATS))
            sections = stored_sections(_get(_SECTIONS))
            failed = []
            built = self._build(report, started_at, window_end, formats, sections, failed)
            if not built:
                raise CoreException(message=f"The report could not be built. {_summary(failed)}")
            files = list(built.values())
            emailed = self._email(users, report, window_end, files, sections, list(built), failed)
            telegram = self._telegram(users, report, files, sections, list(built), failed)
            if emailed or telegram:
                _put(_LAST_SENT_AT, iso_z(started_at))
            _put(_LAST_ERROR, _summary(failed))
            self._logger.info("daily report %s: emailed=%s telegram=%s failed=%s",
                              report.get("window_end"), emailed, telegram, len(failed))
            return {
                "emailed": emailed,
                "telegram": telegram,
                "failed": failed,
                "window_start": report.get("window_start"),
                "window_end": report.get("window_end"),
            }

    def _build(self, report, started_at, window_end, formats, sections, failed: list) -> dict[str, tuple]:
        """format → (filename, bytes, mime) for every enabled format that rendered. One failure does not stop the rest."""
        renderers = {"pdf": render_pdf, "html": render_html}
        files = {}
        for fmt in formats:
            try:
                data = renderers[fmt](report, generated_at=started_at, sections=sections)
            except Exception as ex:
                self._logger.exception("daily report %s render failed", fmt)
                failed.append({"channel": FORMAT_LABELS[fmt], "error": f"Could not build: {_error_text(ex)}"})
                continue
            files[fmt] = (report_filename(window_end, fmt), data, FORMAT_MIME[fmt])
        return files

    def _email(self, users, report, window_end, files, sections, formats, failed: list) -> int:
        targets = [user for user in users if (user.email or "").strip()]
        if not targets:
            return 0
        if not smtp_ready():
            failed.append({"channel": "email", "error": "SMTP host and From address are required"})
            return 0
        subject = email_subject(window_end)
        text = email_text(report, sections, formats)
        html = email_html(report, sections, formats)
        sent = 0
        for user in targets:
            try:
                send_mail_with_attachment(user.email, subject, text, html, list(files))
                sent += 1
            except (CoreException, Exception) as ex:
                failed.append({"user_id": user.id, "name": _person(user), "channel": "email",
                               "to": user.email, "error": _error_text(ex)})
        return sent

    def _telegram(self, users, report, files, sections, formats, failed: list) -> int:
        """One document per file; the full caption goes on the first. A recipient counts if any file arrived."""
        caption = telegram_caption(report, sections, formats)
        sent = 0
        for user in users:
            if not user.telegram_chat_id:
                continue
            delivered = False
            for index, (filename, data, _mime) in enumerate(files):
                outcome = self.alerts_api.dm_document(int(user.telegram_chat_id),
                                                      caption if index == 0 else filename, filename, data)
                if outcome.get("ok"):
                    delivered = True
                    continue
                failed.append({"user_id": user.id, "name": _person(user), "channel": "telegram", "file": filename,
                               "error": outcome.get("error") or "Telegram did not accept the document"})
            if delivered:
                sent += 1
        return sent


@bean
class DailyReportScheduler:
    daily_report_uc: DailyReportUseCase
    logger_service: LoggerService

    def init(self, **kwargs):
        self._logger = self.logger_service.get_file_logger("daily-report")

    def start(self):
        self._run()

    @threaded
    @repeat(interval=60)
    def _run(self):
        try:
            self.daily_report_uc.tick()
        except (CoreException, Exception) as ex:
            self._logger.exception("daily report check failed")
