from dataclasses import dataclass
from typing import Protocol
from urllib.parse import quote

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

    def claim_group(self, code: str, chat_id: int, title: str, telegram_username: str) -> dict:
        ...

    def sync_topic(self, chat_id: int, thread_id: int, title: str) -> dict:
        ...

    def save_panel_message(self, chat_id: int, category: str, thread_id: int, message_id: int) -> dict:
        ...

    def save_keyed_message(self, chat_id: int, key: str, thread_id, message_id) -> dict:
        ...

    def actor(self, telegram_username: str) -> dict:
        ...

    def mute_check(self, service: str, unit: str, category: str, checker: str) -> bool:
        ...

    def officer(self, telegram_username: str) -> dict:
        ...

    def leave_duty(self, telegram_username: str, kind: str, ref: str) -> dict:
        ...

    def unmute_check(self, telegram_username: str, service: str, unit: str, category: str, checker: str) -> dict:
        ...

    def take_problem(self, telegram_username: str, scope: dict) -> dict:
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

    def claim_group(self, code: str, chat_id: int, title: str, telegram_username: str) -> dict:
        result = self._result(self._session.post(
            f"{self.config.url}/telegram/claim",
            json={
                "code": code,
                "chat_id": chat_id,
                "title": title,
                "telegram_username": telegram_username,
            },
        ))
        return result if isinstance(result, dict) else {"ok": False}

    def sync_topic(self, chat_id: int, thread_id: int, title: str) -> dict:
        result = self._result(self._session.post(
            f"{self.config.url}/telegram/topic",
            json={"chat_id": chat_id, "thread_id": thread_id, "title": title},
        ))
        return result if isinstance(result, dict) else {"ok": False}

    def save_panel_message(self, chat_id: int, category: str, thread_id: int, message_id: int) -> dict:
        try:
            result = self._result(self._session.post(
                f"{self.config.url}/telegram/panel-message",
                json={
                    "chat_id": chat_id,
                    "category": category,
                    "thread_id": thread_id,
                    "message_id": message_id,
                },
            ))
            return result if isinstance(result, dict) else {"ok": False}
        except BaseException:
            self.logger_service.get_file_logger("adminapi").exception(
                "could not persist panel message %s for %s", message_id, category,
            )
            return {"ok": False}

    def save_keyed_message(self, chat_id: int, key: str, thread_id, message_id) -> dict:
        try:
            result = self._result(self._session.post(
                f"{self.config.url}/telegram/keyed-message",
                json={
                    "chat_id": chat_id,
                    "key": key,
                    "thread_id": thread_id,
                    "message_id": message_id,
                },
            ))
            return result if isinstance(result, dict) else {"ok": False}
        except BaseException:
            self.logger_service.get_file_logger("adminapi").exception(
                "could not persist telegram message %s", key,
            )
            return {"ok": False}

    def actor(self, telegram_username: str) -> dict:
        result = self._result(self._session.post(
            f"{self.config.url}/telegram/actor",
            json={"telegram_username": telegram_username},
        ))
        return result if isinstance(result, dict) else {"ok": False}

    def mute_check(self, service: str, unit: str, category: str, checker: str) -> bool:
        service = (service or "").strip()
        checker = (checker or "").strip()
        unit = (unit or "").strip()
        if not service or not checker or not unit:
            return False
        try:
            self._result(self._session.post(
                f"{self.config.url}/settings/service/{quote(service, safe='')}",
                json={"track_check": {
                    "unit": unit,
                    "category": (category or "").strip(),
                    "checker": checker,
                    "tracked": False,
                }},
            ))
        except Exception:
            self.logger_service.get_file_logger("adminapi").exception(
                "could not mute %s on %s", checker, service,
            )
            return False
        return True

    def officer(self, telegram_username: str) -> dict:
        result = self._result(self._session.post(
            f"{self.config.url}/telegram/officer",
            json={"telegram_username": telegram_username},
        ))
        return result if isinstance(result, dict) else {"ok": False}

    def leave_duty(self, telegram_username: str, kind: str, ref: str) -> dict:
        result = self._result(self._session.post(
            f"{self.config.url}/telegram/officer/leave",
            json={"telegram_username": telegram_username, "kind": kind, "ref": str(ref)},
        ))
        return result if isinstance(result, dict) else {"ok": False}

    def unmute_check(self, telegram_username: str, service: str, unit: str, category: str, checker: str) -> dict:
        try:
            result = self._result(self._session.post(
                f"{self.config.url}/telegram/officer/unmute",
                json={
                    "telegram_username": telegram_username,
                    "service": service,
                    "unit": unit,
                    "category": category,
                    "checker": checker,
                },
            ))
        except Exception:
            self.logger_service.get_file_logger("adminapi").exception("could not enable %s on %s", checker, service)
            return {"ok": False}
        return result if isinstance(result, dict) else {"ok": False}

    def take_problem(self, telegram_username: str, scope: dict) -> dict:
        result = self._result(self._session.post(
            f"{self.config.url}/telegram/officer/take",
            json={"telegram_username": telegram_username, "scope": scope if isinstance(scope, dict) else {}},
        ))
        return result if isinstance(result, dict) else {"ok": False}

    @staticmethod
    def _result(response):
        response.raise_for_status()
        data = response.json()
        if isinstance(data, dict) and "result" in data:
            return data["result"]
        return data
