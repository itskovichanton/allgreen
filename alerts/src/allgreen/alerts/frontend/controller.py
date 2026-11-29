from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.pipeline import ActionRunner

from src.allgreen.alerts.backend.usecase.alerts import Alerts, Alert, Platform


@bean
class Controller:
    action_runner: ActionRunner
    alerts: Alerts

    async def post(self, a: Alert, platforms: list[Platform] = None):
        return await self.action_runner.run(self.alerts.post, call={"a": a, "platforms": platforms}, unbox_call=True)
