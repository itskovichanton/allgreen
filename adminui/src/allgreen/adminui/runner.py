"""Flet-сервер: всегда браузер, host/port из config.yml."""

from typing import Callable, Protocol

import flet as ft
from src.mybootstrap_ioc_itskovichanton.ioc import bean

PageHandler = Callable[[ft.Page], None]


class FletServer(Protocol):
    """Точка запуска UI. Другие проекты инжектят этот протокол и вызывают start()."""

    def start(self, main: PageHandler) -> None:
        """Поднимает Flet в браузере и блокируется, пока процесс жив."""
        ...


@bean(port=("server.port", int, 8550), host=("server.host", str, "127.0.0.1"))
class FletServerImpl(FletServer):
    """Flet всегда в WEB_BROWSER на server.host:server.port."""

    def start(self, main: PageHandler) -> None:
        ft.run(
            main,
            view=ft.AppView.WEB_BROWSER,
            host=self.host,
            port=self.port,
            assets_dir=None,
        )
