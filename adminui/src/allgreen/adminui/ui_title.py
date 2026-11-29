"""Общее имя приложения для UI: ui.title или app.name."""

from src.mybootstrap_ioc_itskovichanton.config import ConfigService


def resolve_ui_title(config_service: ConfigService, ui_title: str | None = None) -> str:
    """
    Если в config задан ui.title — он.
    Иначе app.name из config.yml (не full_name с версией/профилем).
    """
    t = (ui_title or "").strip()
    if t:
        return t
    try:
        name = (config_service.get_config().app.name or "").strip()
        if name:
            return name
    except Exception:
        pass
    return config_service.app_name() or "app"
