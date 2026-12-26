"""Soft and hard merge of a catalog card with a service's allgreen/info.yml. No database here.

Soft fills only empty card fields and adds list items the card does not have yet.
Hard overwrites the card fields the file sets and replaces the lists with the file's.
"""

from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException

from src.allgreen.adminapi.backend.usecase.service_links import _link

MODE_SOFT = "soft"
MODE_HARD = "hard"
SCALAR_FIELDS = ("title", "description", "repo_url", "longread", "tags")

TITLE_MAX = 200
DESCRIPTION_MAX = 2000
REPO_MAX = 500
LONGREAD_MAX = 200_000
TAG_MAX = 40
TAGS_MAX = 24
NAME_MAX = 200
TELEGRAM_MAX = 200
ITEMS_MAX = 40


def parse_mode(value) -> str:
    mode = str(value or "").strip().lower()
    if mode not in (MODE_SOFT, MODE_HARD):
        raise CoreException(message="Sync mode is soft or hard")
    return mode


def is_blank(value) -> bool:
    """Only None, blank text, and a list without a non-blank item are empty."""
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, tuple)):
        return all(is_blank(item) for item in value)
    return False


def _text(value) -> str:
    if value is None or isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return ""
    return str(value).replace("\r\n", "\n").strip()


def _one_line(value) -> str:
    return " ".join(_text(value).split())


def _telegram(value) -> str:
    return _one_line(value).lstrip("@").strip()


def contact_item(item) -> dict:
    if not isinstance(item, dict):
        raise CoreException(message="Each contact needs a name")
    name = _one_line(item.get("name"))
    description = _text(item.get("description"))
    telegram = _telegram(item.get("telegram"))
    if not name:
        raise CoreException(message="Each contact needs a name")
    if len(name) > NAME_MAX:
        raise CoreException(message=f"A contact name is at most {NAME_MAX} characters")
    if len(description) > DESCRIPTION_MAX:
        raise CoreException(message=f"A contact description is at most {DESCRIPTION_MAX} characters")
    if len(telegram) > TELEGRAM_MAX:
        raise CoreException(message=f"A Telegram name is at most {TELEGRAM_MAX} characters")
    return {"name": name, "description": description or None, "telegram": telegram or None}


def workgroup_item(item) -> dict:
    if not isinstance(item, dict):
        raise CoreException(message="Each workgroup needs a title")
    title = _one_line(item.get("title"))
    telegram = _one_line(item.get("telegram"))
    if not title:
        raise CoreException(message="Each workgroup needs a title")
    if len(title) > NAME_MAX:
        raise CoreException(message=f"A workgroup title is at most {NAME_MAX} characters")
    if len(telegram) > TELEGRAM_MAX:
        raise CoreException(message=f"A Telegram group is at most {TELEGRAM_MAX} characters")
    return {"title": title, "telegram": telegram or None}


def link_item(item) -> dict:
    title, url = _link(item)
    return {"title": title, "url": url}


def link_key(item: dict) -> tuple:
    return _one_line(item.get("title")).casefold(), _text(item.get("url"))


def contact_key(item: dict) -> tuple:
    return _one_line(item.get("name")).casefold(), _telegram(item.get("telegram")).casefold()


def workgroup_key(item: dict) -> tuple:
    return (_one_line(item.get("title")).casefold(),)


def _dedupe(items: list[dict], key) -> list[dict]:
    seen = set()
    result = []
    for item in items:
        k = key(item)
        if k in seen:
            continue
        seen.add(k)
        result.append(item)
    return result


def strict_items(raw, parse, key, label: str) -> list[dict]:
    """Items an editor sent. A bad item fails the whole save."""
    if raw is None:
        raw = []
    if not isinstance(raw, list):
        raise CoreException(message=f"{label} must be a list")
    if len(raw) > ITEMS_MAX:
        raise CoreException(message=f"A service can have at most {ITEMS_MAX} {label.lower()}")
    return _dedupe([parse(item) for item in raw], key)


def _lenient_items(raw, parse, key) -> list[dict]:
    """Items from info.yml. A bad item is dropped so the rest of the card still syncs."""
    items = []
    for item in raw if isinstance(raw, list) else []:
        try:
            items.append(parse(item))
        except CoreException:
            continue
    return _dedupe(items, key)[:ITEMS_MAX]


def _tags(value) -> list[str]:
    raw = value if isinstance(value, list) else _text(value).split(",")
    tags: list[str] = []
    for item in raw:
        tag = _text(item)
        if not tag or len(tag) > TAG_MAX or any(ch.isspace() for ch in tag):
            continue
        if tag not in tags:
            tags.append(tag)
    return tags[:TAGS_MAX]


def _limited(value, limit: int) -> str | None:
    text = _text(value)
    return text if text and len(text) <= limit else None


def clean_info(raw) -> dict:
    """The /allgreen/info payload, trimmed to what the catalog accepts. Unusable values become empty."""
    raw = raw if isinstance(raw, dict) else {}
    description = _text(raw.get("description"))[:DESCRIPTION_MAX]
    longread = _text(raw.get("longread"))[:LONGREAD_MAX]
    return {
        "title": _limited(_one_line(raw.get("title")), TITLE_MAX),
        "description": description or None,
        "repo_url": _limited(raw.get("repo_url"), REPO_MAX),
        "longread": longread or None,
        "tags": _tags(raw.get("tags")),
        "links": _lenient_items(raw.get("links"), link_item, link_key),
        "contacts": _lenient_items(raw.get("contacts"), contact_item, contact_key),
        "workgroups": _lenient_items(raw.get("workgroups"), workgroup_item, workgroup_key),
    }


def scalar_updates(card: dict, info: dict, mode: str) -> dict:
    """Card fields to write. A blank value in the file never clears the card."""
    updates = {}
    for field in SCALAR_FIELDS:
        incoming = info.get(field)
        if is_blank(incoming):
            continue
        current = card.get(field)
        if mode == MODE_SOFT and not is_blank(current):
            continue
        if current == incoming:
            continue
        updates[field] = incoming
    return updates


def merge_items(existing: list[dict], incoming: list[dict], key, mode: str) -> list[dict]:
    """Hard: the file's list. Soft: the card's list plus file items it does not have yet."""
    if mode == MODE_HARD:
        return _dedupe(list(incoming), key)[:ITEMS_MAX]
    result = list(existing)
    seen = {key(item) for item in existing}
    for item in incoming:
        if len(result) >= ITEMS_MAX:
            break
        k = key(item)
        if k in seen:
            continue
        seen.add(k)
        result.append(item)
    return result
