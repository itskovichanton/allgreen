"""Downloadable Health History snapshot (PDF or self-contained HTML) of one journal day. No IoC here."""

from dataclasses import dataclass
from typing import Callable

from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException, ERR_REASON_VALIDATION

from src.allgreen.serviceapi.backend.usecase.health_snapshot_content import snapshot_filename
from src.allgreen.serviceapi.backend.usecase.health_snapshot_html import render_html
from src.allgreen.serviceapi.backend.usecase.health_snapshot_pdf import render_pdf
from src.allgreen.serviceapi.backend.utc import iso_z, utc_now

_FORMATS: dict[str, tuple[str, Callable[..., bytes]]] = {
    "pdf": ("application/pdf", render_pdf),
    "html": ("text/html; charset=utf-8", render_html),
}


@dataclass
class HealthSnapshot:
    content: bytes
    media_type: str
    filename: str

    def headers(self) -> dict:
        return {
            "Content-Disposition": f'attachment; filename="{self.filename}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        }


def snapshot_format(value) -> str:
    fmt = str(value or "").strip().lower()
    if fmt not in _FORMATS:
        raise CoreException(message="Format must be pdf or html", reason=ERR_REASON_VALIDATION)
    return fmt


def render_snapshot(journal: dict, fmt: str, generated_at: str | None = None) -> HealthSnapshot:
    """journal is the service_history JSON plus service, category and kind."""
    fmt = snapshot_format(fmt)
    media_type, render = _FORMATS[fmt]
    return HealthSnapshot(
        content=render(journal, generated_at=generated_at),
        media_type=media_type,
        filename=snapshot_filename(journal, fmt),
    )


def build_snapshot(service_history: Callable[[dict], dict], args: dict) -> HealthSnapshot:
    """args are the service_history args plus format. The format is checked before the journal is loaded."""
    args = args if isinstance(args, dict) else {}
    fmt = snapshot_format(args.get("format"))
    journal = service_history(args)
    machines = str(args.get("kind") or "").strip().lower() == "machines"
    journal = {
        **journal,
        "service": "" if machines else str(args.get("service") or "").strip(),
        "category": "" if machines else str(args.get("category") or "").strip(),
        "kind": "machines" if machines else "service",
    }
    return render_snapshot(journal, fmt, generated_at=iso_z(utc_now()))
