import json


def logger_channel(checker: str, message: str) -> str:
    """Logger name from a single-logger idle payload, otherwise the checker suffix."""
    text = message or ""
    if text.lower().startswith("warning:"):
        text = text[8:]
    machine_at = text.find("\n\nMachine:")
    if machine_at >= 0:
        text = text[:machine_at]
    text = text.strip()
    if text.startswith("{"):
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            data = None
        if isinstance(data, dict) and data:
            return str(next(iter(data)))
    prefix = "_logger_idle_"
    if (checker or "").lower().startswith(prefix):
        return checker[len(prefix):]
    return checker or ""


def is_logger_idle_checker(checker: str) -> bool:
    name = (checker or "").strip().lower()
    return name == "_logger_idle" or name.startswith("_logger_idle_")


def logger_idle_card_name(service: str, category: str, checker: str, message: str) -> str:
    channel = logger_channel(checker, message)
    return f"⚙️ {service}-{category} - Логгер '{channel}' перестал писать"
