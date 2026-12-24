# noinspection PyPackageRequirements
from src.mybootstrap_core_itskovichanton.app import Application
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.alerts.backend.usecase.deploy_control_panel import DeployControlPanel
from src.allgreen.alerts.backend.usecase.duty_cards import DutyCards
from src.allgreen.alerts.backend.usecase.duty_commands import DutyCommands
from src.allgreen.alerts.backend.usecase.duty_takes import DutyTakes
from src.allgreen.alerts.backend.usecase.group_bind import ForumBinding
from src.allgreen.alerts.backend.usecase.integration_sync import IntegrationSync
from src.allgreen.alerts.backend.usecase.pin_bot import PinBot
from src.allgreen.alerts.backend.usecase.telegrambot import TelegramBotClient
from src.allgreen.alerts.frontend.server import Server


@bean
class AlertsApp(Application):
    server: Server
    logger_service: LoggerService
    control_panel: DeployControlPanel
    duty_cards: DutyCards
    duty_commands: DutyCommands
    duty_takes: DutyTakes
    forum_binding: ForumBinding
    pin_bot: PinBot
    integration_sync: IntegrationSync
    tg: TelegramBotClient

    def run(self):
        self.server.start()
