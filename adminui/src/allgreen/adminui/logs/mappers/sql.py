"""Маппер sql-логов (инфраструктура)."""

from src.allgreen.adminui.logs.mappers.base import LogMapperRegistry, cell, contains_any
from src.allgreen.adminui.logs.models import ColumnDef
from src.mybootstrap_ioc_itskovichanton.ioc import bean


@bean
class SqlLogMapper:
    """
    Колонки: запрос, параметры, результат, время выполнения.
    Поля: kwargs.proc_name|kwargs.query, kwargs.parameters, result, elapsed.
    """

    kind = "sql"
    registry: LogMapperRegistry

    def init(self, **kwargs):
        self.registry.register(self)

    def columns(self) -> list[ColumnDef]:
        return [
            ColumnDef("t", "Время"),
            ColumnDef("query", "Запрос"),
            ColumnDef("parameters", "Параметры"),
            ColumnDef("result", "Результат"),
            ColumnDef("elapsed", "Время выполнения"),
        ]

    def map_row(self, entry: dict) -> dict[str, str]:
        kwargs = entry.get("kwargs") or {}
        query = kwargs.get("proc_name") or kwargs.get("query") or ""
        result = entry.get("result")
        if result is None and entry.get("error"):
            result = entry.get("error")
        return {
            "t": cell(entry.get("t"), 32),
            "query": cell(query),
            "parameters": cell(kwargs.get("parameters")),
            "result": cell(result),
            "elapsed": cell(entry.get("elapsed")),
        }

    def include_row(self, mapped: dict[str, str]) -> bool:
        """Служебные запросы к RDB$ / IS_MONOPOL не показываем."""
        return not contains_any(mapped.get("query") or "", ["RDB$DATABASE", "IS_MONOPOL"])
