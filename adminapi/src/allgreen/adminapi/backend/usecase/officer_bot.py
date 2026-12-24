from typing import Protocol

from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException
from src.mybootstrap_pyauth_itskovichanton.entities import Session
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction

from src.allgreen.adminapi.backend.apis.service_api import ServiceApi
from src.allgreen.adminapi.backend.repo.schema import DUTY_ROLE_PRIMARY
from src.allgreen.adminapi.backend.repo.user import DBUserRepo
from src.allgreen.adminapi.backend.usecase.machine_duty import MachineDutyUseCase
from src.allgreen.adminapi.backend.usecase.service_duty import ServiceDutyUseCase
from src.allgreen.adminapi.backend.usecase.system_settings import _verified_user


class OfficerBotUseCase(Protocol):

    def snapshot(self, session: Session, telegram_username: str) -> dict:
        ...

    def leave(self, session: Session, telegram_username: str, kind: str, ref: str) -> dict:
        ...

    def unmute(self, session: Session, telegram_username: str, service: str, unit: str,
               category: str, checker: str) -> dict:
        ...

    def take(self, session: Session, telegram_username: str, scope: dict) -> dict:
        ...


def _clean(value) -> str:
    return str(value or "").strip()


def _role_word(role: str) -> str:
    return "Primary" if role == DUTY_ROLE_PRIMARY else "Backup"


@bean
class OfficerBotUseCaseImpl(OfficerBotUseCase):
    """Private-chat answers for the officer: what they cover, and leaving or enabling a check."""

    get_user_action: GetUserAction
    user_repo: DBUserRepo
    service_duty_uc: ServiceDutyUseCase
    machine_duty_uc: MachineDutyUseCase
    service_api: ServiceApi
    logger_service: LoggerService

    def init(self, **kwargs):
        self._logger = self.logger_service.get_file_logger("officer-bot")

    def snapshot(self, session: Session, telegram_username: str) -> dict:
        self._service_only(session)
        user = _verified_user(telegram_username)
        if user is None:
            return {"ok": False, "reason": "unverified"}
        duties = self.service_duty_uc.coverage_for(user.id) + self.machine_duty_uc.coverage_for(user.id)
        mutes, failed = self._mutes(duties)
        return {
            "ok": True,
            "user_id": user.id,
            "name": _clean(user.name) or _clean(user.username),
            "duties": duties,
            "mutes": mutes,
            "mutes_error": failed,
        }

    def leave(self, session: Session, telegram_username: str, kind: str, ref: str) -> dict:
        self._service_only(session)
        user = _verified_user(telegram_username)
        if user is None:
            return {"ok": False, "reason": "unverified"}
        kind = _clean(kind)
        if kind == "service":
            result = self.service_duty_uc.leave_owned(user.id, ref)
        elif kind == "machine":
            result = self.machine_duty_uc.leave_owned(user.id, ref)
        else:
            return {"ok": False, "reason": "unknown"}
        result["ok"] = bool(result.get("cleared"))
        return result

    def unmute(self, session: Session, telegram_username: str, service: str, unit: str,
               category: str, checker: str) -> dict:
        self._service_only(session)
        user = _verified_user(telegram_username)
        if user is None:
            return {"ok": False, "reason": "unverified"}
        service = _clean(service)
        checker = _clean(checker)
        unit = _clean(unit)
        if not service or not checker or not unit:
            return {"ok": False, "reason": "unknown"}
        if not self._owns_service(user.id, service):
            return {"ok": False, "reason": "duty"}
        try:
            self.service_api.apply_service_health_settings(service, {"track_check": {
                "unit": unit,
                "category": _clean(category),
                "checker": checker,
                "tracked": True,
            }})
        except Exception:
            self._logger.exception("could not enable %s on %s", checker, service)
            return {"ok": False, "reason": "save"}
        return {"ok": True}

    def take(self, session: Session, telegram_username: str, scope: dict) -> dict:
        """Who is taking a problem message, and which duty lets them."""
        self._service_only(session)
        user = _verified_user(telegram_username)
        if user is None:
            return {"ok": False, "reason": "unverified"}
        scope = scope if isinstance(scope, dict) else {}
        kind = _clean(scope.get("kind"))
        if kind == "machine":
            ip = _clean(scope.get("ip"))
            role = self.machine_duty_uc.roles([ip]).get(ip, {}).get(user.id) if ip else None
            found = {"role": role, "machine": False, "label": self.machine_duty_uc.label(ip)} if role else None
        elif kind == "service":
            ips = scope.get("machine_ips") if isinstance(scope.get("machine_ips"), list) else []
            found = self.service_duty_uc.take_role(user.id, _clean(scope.get("service")), ips)
        else:
            return {"ok": False, "reason": "unknown"}
        if not found:
            return {"ok": False, "reason": "duty"}
        duty = f"{_role_word(found['role'])} machine duty" if found.get("machine") else \
            f"{_role_word(found['role'])} duty"
        return {
            "ok": True,
            "user_id": user.id,
            "name": _clean(user.name) or _clean(user.username),
            "telegram_username": _clean(user.telegram_username).lstrip("@"),
            "role": found["role"],
            "machine": bool(found.get("machine")),
            "label": found.get("label") or "",
            "duty_line": f"{duty} for {found.get('label') or 'this'}.",
        }

    def _owns_service(self, user_id: int, service: str) -> bool:
        wanted = service.lower()
        for item in self.service_duty_uc.coverage_for(user_id):
            names = {_clean(item.get("name")).lower(), _clean(item.get("deploy_name")).lower()}
            if wanted in names:
                return True
        return False

    def _mutes(self, duties: list[dict]) -> tuple[list[dict], bool]:
        found = []
        seen = set()
        failed = False
        for duty in duties:
            if duty.get("kind") != "service":
                continue
            name = _clean(duty.get("name"))
            if not name:
                continue
            try:
                view = self.service_api.service_health_settings(name) or {}
            except Exception:
                self._logger.exception("could not read mutes for %s", name)
                failed = True
                continue
            for row in view.get("muted_checks") or []:
                if not isinstance(row, dict):
                    continue
                item = {
                    "service": _clean(row.get("service")) or name,
                    "unit": _clean(row.get("unit")),
                    "category": _clean(row.get("category")),
                    "checker": _clean(row.get("checker")),
                }
                if not item["checker"] or not (item["unit"] or item["category"]):
                    continue
                key = (item["service"].lower(), item["unit"], item["category"].lower(), item["checker"].lower())
                if key in seen:
                    continue
                seen.add(key)
                found.append(item)
        return found, failed

    def _service_only(self, session: Session):
        session = self.get_user_action.run(session)
        account = session.account
        if not account or account.username not in getattr(self.user_repo, "_service_users", {}):
            raise CoreException(message="Access denied")
        return session
