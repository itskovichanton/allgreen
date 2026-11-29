"""Fallback-маппер для неизвестных kind (инфраструктура)."""

from src.allgreen.adminui.logs.mappers.base import LogMapperRegistry, cell
from src.allgreen.adminui.logs.models import ColumnDef
from src.mybootstrap_ioc_itskovichanton.ioc import bean


@bean
class GenericLogMapper:
    """Колонки: время + компактный summary полей записи."""

    kind = "generic"
    registry: LogMapperRegistry

    def init(self, **kwargs):
        self.registry.register(self)
        self.registry.set_generic(self)

    def columns(self) -> list[ColumnDef]:
        return [
            ColumnDef("t", "Время"),
            ColumnDef("summary", "Данные"),
        ]

    def map_row(self, entry: dict) -> dict[str, str]:
        skip = {"t", "taskName"}
        parts = []
        for key, value in entry.items():
            if key in skip or value is None:
                continue
            parts.append(f"{key}={cell(value, 120)}")
            if len(parts) >= 12:
                break
        return {
            "t": cell(entry.get("t"), 32),
            "summary": cell(" | ".join(parts), 600),
        }
