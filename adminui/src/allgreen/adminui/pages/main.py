"""Главная: ОбщЧасть в либе, СпецЧасть — продукт (MainContent.body)."""

from typing import Protocol

import flet as ft
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.adminui.components.gallery import component_gallery
from src.allgreen.adminui.pages.nav import AppNav
from src.allgreen.adminui.pages.shell import AppShell, current_user
from src.allgreen.adminui.theme import accent_button_style, apply_theme

__all__ = [
    "MainContent",
    "MainPage",
    "DefaultMainContent",
    "accent_button",
    "current_user",
    "mount_app_shell",
]


class MainContent(Protocol):
    """СпецЧасть: продукт наполняет только внутренний контейнер."""

    def body(self, page: ft.Page) -> ft.Control:
        ...


def mount_app_shell(page: ft.Page, content: ft.Control, *, title: str | None = None) -> None:
    """Фон на весь экран. Для ОбщЧасти; СпецЧасть сюда не кладут."""
    apply_theme(page, fill=True)
    if title:
        page.title = title
    page.add(content)


def accent_button(text: str, **kwargs) -> ft.FilledButton:
    kwargs.setdefault("height", 48)
    kwargs.setdefault("width", 280)
    kwargs.setdefault("style", accent_button_style())
    return ft.FilledButton(text, **kwargs)


@bean
class DefaultMainContent(MainContent):
    """Заглушка СпецЧасти. Продукт перекрывает MainPageImpl после bootstrap."""

    def body(self, page: ft.Page) -> ft.Control:
        return component_gallery()


@bean
class MainPage:
    """ОбщЧасть всех админок: шапка с вкладками, подвал, слот под СпецЧасть."""

    content: MainContent
    app_shell: AppShell
    app_nav: AppNav

    def init(self, **kwargs):
        self.app_nav.register(
            "Главная",
            "/main",
            icon=ft.Icons.HOME_OUTLINED,
            order=10,
            mount=self.mount,
        )

    def mount(self, page: ft.Page) -> None:
        self.app_shell.mount(page, self.content.body(page), title=self.app_shell.app_name)
