from fastcore.parallel import threaded
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_core_itskovichanton.utils import repeat
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.alerts.backend.apis.adminapi import AdminApi
from src.allgreen.alerts.backend.usecase.telegrambot import TelegramBotClient


@bean
class IntegrationSync:
    tg: TelegramBotClient
    admin: AdminApi
    logger_service: LoggerService

    def init(self, **kwargs):
        self._logger = self.logger_service.get_file_logger("integrations")
        self._watch()

    @threaded
    @repeat(interval=30)
    def _watch(self):
        try:
            settings = self.admin.runtime()
        except BaseException:
            self._logger.exception("settings are not reachable")
            return
        token = str(settings.get("telegram_token") or "")
        chat_id = settings.get("telegram_chat_id") or ""
        topics = settings.get("telegram_topics") or {}
        panels = settings.get("telegram_panels") or {}
        keyed = settings.get("telegram_keyed_messages") or {}
        if not token:
            return
        try:
            self.tg.apply(
                token,
                chat_id,
                topics if isinstance(topics, dict) else {},
                panels if isinstance(panels, dict) else {},
            )
            self.tg.restore_keyed_messages(keyed if isinstance(keyed, dict) else {})
        except BaseException:
            self._logger.exception("telegram settings were not applied")
