from src.mybootstrap_core_itskovichanton.app import Application
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_ioc_itskovichanton.ioc import bean

import src.mbulakui.bootstrap  # noqa: F401
from src.mbulakui.presenter.server import Server


@bean
class UITestApp(Application):
    """Тестовое приложение: Flet UI + MbulakUIAPISupport."""
    logger_service: LoggerService
    server: Server

    def run(self):
        self.logger_service.get_file_logger("test").info({"a":3})
        self.server.start()
