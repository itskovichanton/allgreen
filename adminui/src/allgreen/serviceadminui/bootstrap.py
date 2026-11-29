"""Импорт регистрирует все @bean либы, включая заглушку DefaultMainContent.

Продукт импортирует этот модуль, затем свой MainPageImpl — последний bind СпецЧасти побеждает.
"""

from src.mbulakui.frontend.support import MbulakUIAPISupport  # noqa: F401
from src.mbulakui.infra.db import Database  # noqa: F401
from src.mbulakui.infra.password import Md5PasswordValidator  # noqa: F401
from src.mbulakui.logs.catalog import LogCatalog  # noqa: F401
from src.mbulakui.logs.mappers.base import LogMapperRegistry  # noqa: F401
from src.mbulakui.logs.mappers.generic import GenericLogMapper  # noqa: F401
from src.mbulakui.logs.mappers.http import HttpLogMapper  # noqa: F401
from src.mbulakui.logs.mappers.outgoing import OutgoingLogMapper  # noqa: F401
from src.mbulakui.logs.mappers.outgoing_http import OutgoingHttpLogMapper  # noqa: F401
from src.mbulakui.logs.mappers.shell import ShellLogMapper  # noqa: F401
from src.mbulakui.logs.mappers.sql import SqlLogMapper  # noqa: F401
from src.mbulakui.logs.query import LogQueryService  # noqa: F401
from src.mbulakui.logs.reader import LogReader  # noqa: F401
from src.mbulakui.pages.files import FilesPage  # noqa: F401
from src.mbulakui.pages.login import LoginPage  # noqa: F401
from src.mbulakui.pages.logs import LogsPage  # noqa: F401
from src.mbulakui.pages.main import DefaultMainContent, MainPage  # noqa: F401
from src.mbulakui.pages.misc import MiscPage  # noqa: F401
from src.mbulakui.pages.nav import AppNav  # noqa: F401
from src.mbulakui.pages.router import UiRouter  # noqa: F401
from src.mbulakui.pages.shell import AppShell  # noqa: F401
from src.mbulakui.pages.users import UsersPage  # noqa: F401
from src.mbulakui.repo.user import PeeweeUserRepoImpl  # noqa: F401
from src.mbulakui.usecase.login import LoginUseCaseImpl  # noqa: F401
from src.mbulakui.usecase.users import UsersUseCaseImpl  # noqa: F401
