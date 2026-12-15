import json
import re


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


def logger_idle_checker(channel: str) -> str:
    slug = re.sub(r"[^0-9A-Za-z_]+", "_", str(channel or "").strip()).strip("_")
    return "_logger_idle_" + (slug or "logger")


def logger_payload(message: str):
    text = message or ""
    if text.lower().startswith("warning:"):
        text = text[8:]
    machine_at = text.find("\n\nMachine:")
    if machine_at >= 0:
        text = text[:machine_at]
    text = text.strip()
    if not text.startswith("{"):
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def logger_idle_problems(message) -> list[tuple[str, dict]]:
    """Channels that have stopped writing. A quiet logger inside its limit is not a problem."""
    if isinstance(message, dict):
        data = message
    else:
        data = logger_payload(message if isinstance(message, str) else "")
    if not data:
        return []
    problems = []
    for name, row in data.items():
        if isinstance(row, dict) and row.get("idle_too_long") is True:
            problems.append((str(name), row))
    return problems


def live_logger_checkers(results) -> set[str]:
    """Checker ids worth keeping. The combined `_logger_idle` row is never one of them."""
    live = set()
    for item in results or []:
        if not isinstance(item, dict) or not is_logger_idle_checker(str(item.get("checker") or "")):
            continue
        checker = str(item.get("checker") or "").strip()
        split = checker.lower() in ("", "_logger_idle")
        output = item.get("output")
        for channel, _row in logger_idle_problems(output):
            child = logger_idle_checker(channel) if split else checker
            live.add(child.lower())
    return live


def without_logger_idle(result):
    """Drop logger-idle rows from the service summary. Those cards are published on their own."""
    if not isinstance(result, dict) or not isinstance(result.get("results"), list):
        return result
    kept = [
        item for item in result["results"]
        if not (isinstance(item, dict) and is_logger_idle_checker(str(item.get("checker") or "")))
    ]
    if len(kept) == len(result["results"]):
        return result
    copied = dict(result)
    copied["results"] = kept
    return copied


def logger_idle_card_name(service: str, category: str, checker: str, message: str) -> str:
    channel = logger_channel(checker, message)
    return f"⚙️ {service}-{category} - Logger '{channel}' stopped writing"
