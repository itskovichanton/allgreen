"""Модели просмотра логов."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional


@dataclass(frozen=True)
class ColumnDef:
    """Колонка таблицы логов."""

    id: str
    title: str
    width: float = 200.0


@dataclass
class LogQuery:
    """Параметры поиска по логам."""

    kind: str
    t_from: Optional[datetime] = None
    t_to: Optional[datetime] = None
    column_filters: dict[str, str] = field(default_factory=dict)
    limit: int = 100


@dataclass
class LogQueryResult:
    """Результат запроса: только limit строк, без всего файла в памяти."""

    columns: list[ColumnDef]
    rows: list[dict[str, str]]
    scanned_lines: int = 0
    truncated: bool = False  # True, если могли быть ещё строки сверх limit
