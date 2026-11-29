"""Общая Flet-библиотека UI.

Другие проекты: import src.mbulakui.bootstrap и свой MainPage, затем MbulakUIAPISupport.mount / mount_ui.
"""

from src.mbulakui.components.file_explorer import FileExplorer
from src.mbulakui.frontend.paths import PATH_LOGIN
from src.mbulakui.frontend.support import MbulakUIAPISupport
from src.mbulakui.pages.login import LoginPage
from src.mbulakui.pages.logs import LogsPage
from src.mbulakui.pages.main import MainContent, MainPage, accent_button, current_user
from src.mbulakui.pages.misc import MiscPage
from src.mbulakui.pages.nav import AppNav, NavItem
from src.mbulakui.theme import apply_theme

__all__ = [
    "AppNav",
    "FileExplorer",
    "LoginPage",
    "LogsPage",
    "MainContent",
    "MainPage",
    "MbulakUIAPISupport",
    "MiscPage",
    "NavItem",
    "PATH_LOGIN",
    "accent_button",
    "apply_theme",
    "current_user",
]

