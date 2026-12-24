from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.pipeline import ActionRunner

from src.allgreen.alerts.backend.usecase.alerts import Alerts, Alert, Platform


@bean
class Controller:
    action_runner: ActionRunner
    alerts: Alerts

    async def post(self, a: Alert, platforms: list[Platform] = None):
        return await self.action_runner.run(self.alerts.post, call={"a": a, "platforms": platforms}, unbox_call=True)

    async def dm(self, chat_id: int, text: str, card=None, take=None):
        return await self.action_runner.run(
            self.alerts.dm,
            call={"chat_id": chat_id, "text": text, "card": card, "take": take},
            unbox_call=True,
        )

    async def dm_document(self, chat_id: int, text: str, filename: str, data_base64: str):
        return await self.action_runner.run(
            self.alerts.dm_document,
            call={"chat_id": chat_id, "text": text, "filename": filename, "data_base64": data_base64},
            unbox_call=True,
        )
