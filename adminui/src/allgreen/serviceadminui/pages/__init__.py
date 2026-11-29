"""Общие страницы — LoginPage, LogsPage и ОбщЧасть MainPage в либе, СпецЧасть у продукта."""

from src.mbulakui.pages.files import FilesPage
from src.mbulakui.pages.login import LoginPage
from src.mbulakui.pages.logs import LogsPage
from src.mbulakui.pages.main import MainContent, MainPage, accent_button, current_user
from src.mbulakui.pages.misc import MiscPage
from src.mbulakui.pages.nav import AppNav, NavItem
from src.mbulakui.pages.router import UiRouter
from src.mbulakui.pages.shell import AppShell

__all__ = [
    "AppNav",
    "AppShell",
    "FilesPage",
    "LoginPage",
    "LogsPage",
    "MainContent",
    "MainPage",
    "MiscPage",
    "NavItem",
    "UiRouter",
    "accent_button",
    "current_user",
]

