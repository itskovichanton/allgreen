"""Алерты старта и graceful shutdown по SIGTERM/SIGINT."""
import signal

from src.mybootstrap_core_itskovichanton.alerts import Alert, AlertService
from src.mybootstrap_ioc_itskovichanton.ioc import bean


@bean
class Lifecycle:
    """При init шлёт «app started»; на SIGTERM/SIGINT — «graceful shutdown requested»."""

    alert_service: AlertService

    def init(self, **kwargs):
        self.alert_service.send(Alert(subject="Lifecycle", message="app started"))
        signal.signal(signal.SIGTERM, self._sigterm_handler)
        signal.signal(signal.SIGINT, self._sigterm_handler)

    def _sigterm_handler(self, signum, frame):
        """Обработчик сигналов завершения: алерт, процесс дальше останавливает uvicorn/systemd."""
        self.alert_service.send(Alert(subject="Lifecycle", message=f"graceful shutdown requested, signum={signum}"))
