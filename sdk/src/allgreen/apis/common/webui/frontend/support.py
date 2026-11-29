"""
Монтирование общей mbulakui-админки в FastAPI продукта.

Делегирует HTTP login API и Flet UI в MbulakUIAPISupport; продукт может переопределить MainContent.
"""

import src.mbulakui.bootstrap  # noqa: F401 — регистрация @bean либы

from fastapi import FastAPI
from src.mbulakui.frontend.support import MbulakUIAPISupport
from src.mybootstrap_ioc_itskovichanton.ioc import bean


@bean
class WebUIFastAPISupport:
    """IoC-обёртка над MbulakUIAPISupport для единообразного mount в инфраструктуре."""

    mbulak_ui: MbulakUIAPISupport

    def mount(self, fast_api: FastAPI) -> None:
        """Монтирует REST-маршруты админки (логин, логотип) на FastAPI."""
        self.mbulak_ui.mount(fast_api)

    def mount_ui(self, fast_api: FastAPI) -> None:
        """Монтирует Flet UI на корень `/` после продуктовых маршрутов."""
        self.mbulak_ui.mount_ui(fast_api)
