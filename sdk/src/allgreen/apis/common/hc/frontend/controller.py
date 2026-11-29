"""MVC Actions и контроллер healthcheck: отчёт и принудительный failed (роль doctor)."""

from typing import Any

from greenletio import await_
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.pipeline import Action, ActionRunner
from src.mybootstrap_pyauth_itskovichanton.entities import Caller
from src.mybootstrap_pyauth_itskovichanton.frontend.controller import GetUserAction, CheckCallerRoleAction

from src.allgreen.apis.common.hc.backend.hc import HealthCheckUsecase


@bean
class HealthCheckAction(Action):
    """Action: JSON-снимок всех checks через how_are_you."""

    hc: HealthCheckUsecase

    def run(self, params: Any = None) -> Any:
        """Синхронный вызов how_are_you без параметров."""
        return self.hc.how_are_you()


@bean
class HealthCheckSetFailedAction(Action):
    """Action: set_failed в usecase для тестирования алертов."""

    hc: HealthCheckUsecase

    def run(self, params: Any = None) -> Any:
        """Возвращает строку подтверждения от set_failed."""
        return self.hc.set_failed()


@bean(check_caller_role=("apis.healthcheck.check_caller_role", bool, False))
class HealthCheckController:
    """Опционально требует роль doctor перед вызовом health Actions."""

    healthcheck_action: HealthCheckAction
    healthcheck_set_failed_action: HealthCheckSetFailedAction
    action_runner: ActionRunner
    get_user_action: GetUserAction

    def _validate(self, caller: Caller):
        """При check_caller_role требует роль doctor у сессии caller."""
        if self.check_caller_role:
            session = self.get_user_action.run(caller)
            CheckCallerRoleAction(required_role="doctor", fail_msg="Не достаточно прав").run(session)

    async def check_health(self, caller: Caller):
        """Возвращает dict healthcheck для GET /healthcheck."""
        def _check_role_and_get_health(*args):
            self._validate(caller)
            return self.healthcheck_action.run()

        return await self.action_runner.run(_check_role_and_get_health, call=caller)

    def set_failed(self, caller: Caller):
        """Синхронный путь (await_) для GET /healthcheck/set_failed."""
        def _check_role_and_get_health(*args):
            self._validate(caller)
            return self.healthcheck_set_failed_action.run()

        return await_(self.action_runner.run(_check_role_and_get_health, call=caller))
