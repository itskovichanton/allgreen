from dataclasses import dataclass
from typing import Protocol

import requests
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_fastapi_itskovichanton.utils import parse_response
from src.mybootstrap_pyauth_itskovichanton.entities import AuthArgs

from src.allgreen.serviceapi.backend.entity.common import User


@dataclass
class PaasService:
    name: str = None
    title: str = None
    description: str = None
    deploy_name: str = None


@dataclass
class PaasUser:
    id: int = None
    username: str = None
    name: str = None
    role: str = None
    email: str = None
    additional_contact: str = None
    telegram_username: str = None


@dataclass
class _Config:
    url: str = None
    s2s: AuthArgs = None


class PaaS(Protocol):

    def get_service_team(self, service: str) -> list[User]:
        ...

    def get_machine_team(self, ip: str) -> list[User]:
        ...

    def notify_machine_duty(self, ip: str, subject: str, message: str, take: dict | None = None):
        ...

    def notify_service_duty(self, service: str, subject: str, message: str, machine_ips: list[str] | None = None,
                            card: dict | None = None, take: dict | None = None):
        ...

    def login(self, username, pin):
        ...

    def validate_jwt_token(self, jwt_token):
        ...

    def get_user(self, user_id: int) -> PaasUser:
        ...

    def list_services(self) -> list[PaasService]:
        ...

    def service_sync_state(self, service: str) -> dict:
        """{exists, info_synced_at} of the catalog row."""
        ...

    def apply_service_info(self, service: str, mode: str, info: dict, machine: str = None) -> dict:
        """Write the allgreen/info card into the catalog and mark the service synced."""
        ...

    def fill_empty_service_team(self, service: str, machine: str) -> dict:
        """Copy the machine team onto the service when the service team is empty."""
        ...


@bean(config=("adminapi", _Config, _Config()))
class PaaSImpl(PaaS):

    def init(self, **kwargs):
        self._session = requests.Session()
        if self.config.s2s:
            self._session.auth = (self.config.s2s.username, self.config.s2s.password)
        self._session.timeout = 5

    def get_service_team(self, service: str) -> list[User]:
        return parse_response(
            self._session.get(timeout=20, url=f"{self.config.url}/service/team", params={"service": service}),
            cl=list[User])

    def get_machine_team(self, ip: str) -> list[User]:
        return parse_response(self._session.get(timeout=20, url=f"{self.config.url}/machine/team", params={"ip": ip}),
                              cl=list[User])

    def notify_machine_duty(self, ip: str, subject: str, message: str, take: dict | None = None):
        body = {"ip": ip, "subject": subject or "", "message": message or ""}
        if isinstance(take, dict):
            body["take"] = take
        response = self._session.post(
            timeout=20,
            url=f"{self.config.url}/machine/duty/notify",
            json=body,
        )
        response.raise_for_status()

    def notify_service_duty(self, service: str, subject: str, message: str, machine_ips: list[str] | None = None,
                            card: dict | None = None, take: dict | None = None):
        body = {
            "service": service or "",
            "subject": subject or "",
            "message": message or "",
            "machine_ips": list(machine_ips or []),
        }
        if isinstance(card, dict):
            body["card"] = card
        if isinstance(take, dict):
            body["take"] = take
        response = self._session.post(
            timeout=20,
            url=f"{self.config.url}/service/duty/notify",
            json=body,
        )
        response.raise_for_status()
        payload = response.json() if response.content else {}
        result = payload.get("result") if isinstance(payload, dict) else None
        if isinstance(result, dict) and "ok" in result:
            return bool(result.get("ok"))
        return True

    def login(self, username, pin):
        return parse_response(self._session.post(timeout=20, url=f"{self.config.url}/login/pin",
                                                 json={"username": username, "pin": pin}))

    def validate_jwt_token(self, jwt_token):
        return parse_response(self._session.post(timeout=20, url=f"{self.config.url}/login/validate",
                                                 json={"token": jwt_token}))

    def get_user(self, user_id: int) -> PaasUser:
        return parse_response(
            self._session.get(timeout=20, url=f"{self.config.url}/user", params={"id": user_id}),
            cl=PaasUser)

    def list_services(self) -> list[PaasService]:
        return parse_response(
            self._session.post(timeout=20, url=f"{self.config.url}/service/search", json={"short": True}),
            cl=list[PaasService]) or []

    def service_sync_state(self, service: str) -> dict:
        result = parse_response(
            self._session.get(timeout=20, url=f"{self.config.url}/service/sync-state", params={"service": service}))
        return result if isinstance(result, dict) else {}

    def apply_service_info(self, service: str, mode: str, info: dict, machine: str = None) -> dict:
        # A new catalog row looks up the deploy category through serviceapi, which can be slow.
        result = parse_response(
            self._session.post(timeout=180, url=f"{self.config.url}/service/info-apply",
                               json={"service": service, "mode": mode, "info": info or {},
                                     "machine": machine or ""}))
        return result if isinstance(result, dict) else {}

    def fill_empty_service_team(self, service: str, machine: str) -> dict:
        result = parse_response(
            self._session.post(timeout=20, url=f"{self.config.url}/service/team-fill",
                               json={"service": service, "machine": machine or ""}))
        return result if isinstance(result, dict) else {}
