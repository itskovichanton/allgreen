"""Галерея переиспользуемых компонентов. Первая карточка — проводник."""

from pathlib import Path

import flet as ft

from src.allgreen.adminui.components.file_explorer import FileExplorer
from src.allgreen.adminui.theme import AppColors

SAMPLES_DIR = Path(__file__).resolve().parent / "gallery_samples"


def component_gallery() -> ft.Control:
    """Живой каталог компонентов. Продукт вставляет сюда свои примеры по мере появления."""
    return ft.Column(
        expand=True,
        spacing=12,
        controls=[
            ft.Text(
                "Галерея компонентов",
                size=22,
                weight=ft.FontWeight.W_700,
                color=AppColors.text_primary,
            ),
            ft.Text(
                "Проводник",
                size=16,
                weight=ft.FontWeight.W_600,
                color=AppColors.text_primary,
            ),
            ft.Text(
                "Папки и файлы: имя, размер, дата изменения. Папку можно открыть. "
                "root_dir не даёт подняться выше. Кнопка со стрелкой скачивает файл. "
                "file_filter и folder_filter — регулярные выражения по имени. "
                "Поиск под списком сужает его по подстроке, регулярки при этом остаются. "
                "Список идёт страницами, сортировка — по имени или по дате.",
                size=13,
                color=AppColors.text_secondary,
            ),
            FileExplorer(root_dir=SAMPLES_DIR, searching_enabled=True, expand=True),
        ],
    )
