"""Write a daily-report PDF with fake checklist data so the layout can be reviewed."""

import datetime
from pathlib import Path

import pytest

from src.allgreen.adminapi.backend.usecase.daily_report_pdf import render_pdf

ROOT = Path(__file__).resolve().parents[2]
SAMPLE_PDF = ROOT / "tmp" / "allgreen-daily-report-sample.pdf"
GENERATED_AT = datetime.datetime(2026, 12, 22, 6, 0, 0)


def _service(name, zone, success, overdue, error, waiting):
    counts = {"success": success, "overdue": overdue, "error": error, "waiting": waiting}
    return {
        "service": name,
        "service_name": name,
        "timezone": zone,
        "counts": counts,
        "total": sum(counts.values()),
    }


def _problem(tone, service, checklist, step, time, time_kind, local_time, zone, result):
    return {
        "tone": tone,
        "service": service,
        "service_name": service,
        "checklist": checklist,
        "step": step,
        "time": time,
        "time_kind": time_kind,
        "local_time": local_time,
        "timezone": zone,
        "result": result,
    }


def fake_report() -> dict:
    """A busy but readable day: several stands, mixed tones, and both problem kinds."""
    services = [
        _service("billing", "Asia/Bangkok", 18, 2, 2, 1),
        _service("crm", "Europe/Moscow", 12, 2, 0, 0),
        _service("notifications", "UTC", 20, 0, 0, 0),
        _service("payments", "Asia/Almaty", 9, 0, 1, 2),
        _service("Отчётность", "Europe/Moscow", 6, 1, 1, 0),
    ]
    totals = {tone: sum(item["counts"][tone] for item in services)
              for tone in ("success", "overdue", "error", "waiting")}
    totals["total"] = sum(totals.values())
    problems = [
        _problem(
            "error", "billing", "Morning close",
            "Upload the bank statement",
            "2026-12-21T08:12:00Z", "actual", "2026-12-21 15:12", "Asia/Bangkok",
            "SFTP timeout after 30s. Host 10.0.4.12 refused the connection.",
        ),
        _problem(
            "overdue", "billing", "Morning close",
            "Send the daily close pack",
            "2026-12-21T09:00:00Z", "expected", "2026-12-21 16:00", "Asia/Bangkok",
            "",
        ),
        _problem(
            "error", "billing", "Night watch",
            "Reconcile yesterday's ledger",
            "2026-12-21T22:41:00Z", "actual", "2026-12-22 05:41", "Asia/Bangkok",
            "3 unmatched rows in account 40702. Difference 18 420.00 THB. "
            "The operator note asks to hold the close until treasury confirms the cash-in.",
        ),
        _problem(
            "overdue", "billing", "Night watch",
            "Check the backup job",
            "2026-12-22T04:10:00Z", "expected", "2026-12-22 11:10", "Asia/Bangkok",
            "No heartbeat since 04:10 UTC.",
        ),
        _problem(
            "overdue", "crm", "Desk open",
            "Call back the queued tickets",
            "2026-12-21T07:30:00Z", "expected", "2026-12-21 10:30", "Europe/Moscow",
            "",
        ),
        _problem(
            "overdue", "crm", "Desk open",
            "Refresh the partner directory",
            "2026-12-21T11:00:00Z", "expected", "2026-12-21 14:00", "Europe/Moscow",
            "Still waiting on the 05:00 sync.",
        ),
        _problem(
            "error", "payments", "Batch window",
            "Confirm the overnight batch",
            "2026-12-21T23:18:00Z", "actual", "2026-12-22 06:18", "Asia/Almaty",
            "Batch 88421: 2 transfers stuck in pending. Gateway returned code 51.",
        ),
        _problem(
            "error", "Отчётность", "Утренний обход",
            "Сверить остатки по кассе",
            "2026-12-21T06:45:00Z", "actual", "2026-12-21 09:45", "Europe/Moscow",
            "Расхождение 1 240,50 руб. по кассе №3. Нужна подпись кассира.",
        ),
        _problem(
            "overdue", "Отчётность", "Утренний обход",
            "Выгрузить реестр в банк",
            "2026-12-22T05:00:00Z", "expected", "2026-12-22 08:00", "Europe/Moscow",
            "",
        ),
    ]
    return {
        "window_start": "2026-12-21T06:00:00Z",
        "window_end": "2026-12-22T06:00:00Z",
        "totals": totals,
        "services": services,
        "problems": problems,
    }


@pytest.mark.unit
def test_write_sample_daily_report_pdf():
    data = render_pdf(fake_report(), generated_at=GENERATED_AT)
    assert data.startswith(b"%PDF")
    SAMPLE_PDF.parent.mkdir(parents=True, exist_ok=True)
    SAMPLE_PDF.write_bytes(data)
    print(SAMPLE_PDF)
    assert SAMPLE_PDF.is_file()
    assert SAMPLE_PDF.stat().st_size > 1000
