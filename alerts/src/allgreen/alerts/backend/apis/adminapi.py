from dataclasses import dataclass
from typing import Protocol

from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_pyauth_itskovichanton.entities import AuthArgs


@dataclass
class _Config:
    url: str = ""
    s2s: AuthArgs = None


class AdminApi(Protocol):

    def verify(self, telegram_username: str, chat_id: int) -> dict:
        ...

    def reset_pin(self, telegram_username: str) -> dict:
        ...

    def daily_pins(self) -> list:
        ...

    def runtime(self) -> dict:
        ...


@bean(config=("adminapi", _Config, _Config()))
class AdminApiImpl(AdminApi):
    logger_service: LoggerService

    def init(self, **kwargs):
        self._session = self.logger_service.get_logged_session("adminapi")
        if self.config.s2s:
            self._session.auth = (self.config.s2s.username, self.config.s2s.password)
        self._session.timeout = 30

    def verify(self, telegram_username: str, chat_id: int) -> dict:
        return self._result(self._session.post(
            f"{self.config.url}/telegram/verify",
            json={"telegram_username": telegram_username, "chat_id": chat_id},
        ))

    def reset_pin(self, telegram_username: str) -> dict:
        return self._result(self._session.post(
            f"{self.config.url}/telegram/reset-pin",
            json={"telegram_username": telegram_username},
        ))

    def daily_pins(self) -> list:
        result = self._result(self._session.post(f"{self.config.url}/telegram/daily-pins", json={}))
        return result if isinstance(result, list) else []

    def runtime(self) -> dict:
        result = self._result(self._session.get(f"{self.config.url}/settings/runtime"))
        return result if isinstance(result, dict) else {}

    @staticmethod
    def _result(response):
        response.raise_for_status()
        data = response.json()
        if isinstance(data, dict) and "result" in data:
            return data["result"]
        return data
