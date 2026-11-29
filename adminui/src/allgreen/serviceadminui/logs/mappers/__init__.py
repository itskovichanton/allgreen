"""Мапперы kind → колонки таблицы."""

from src.mbulakui.logs.mappers.base import LogMapperRegistry, LogTableMapper, cell
from src.mbulakui.logs.mappers.generic import GenericLogMapper
from src.mbulakui.logs.mappers.http import HttpLogMapper
from src.mbulakui.logs.mappers.outgoing import OutgoingLogMapper
from src.mbulakui.logs.mappers.outgoing_http import OutgoingHttpLogMapper
from src.mbulakui.logs.mappers.shell import ShellLogMapper
from src.mbulakui.logs.mappers.sql import SqlLogMapper

__all__ = [
    "GenericLogMapper",
    "HttpLogMapper",
    "LogMapperRegistry",
    "LogTableMapper",
    "OutgoingHttpLogMapper",
    "OutgoingLogMapper",
    "ShellLogMapper",
    "SqlLogMapper",
    "cell",
]
