"""Write a daily-report PDF and HTML with fake checklist data so the layout can be reviewed."""

import datetime
from pathlib import Path

import pytest

from src.allgreen.adminapi.backend.usecase.daily_report_html import render_html
from src.allgreen.adminapi.backend.usecase.daily_report_pdf import render_pdf

ROOT = Path(__file__).resolve().parents[2]
SAMPLE_PDF = ROOT / "tmp" / "allgreen-daily-report-sample.pdf"
SAMPLE_HTML = ROOT / "tmp" / "allgreen-daily-report-sample.html"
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
        "health": fake_health(),
    }


WINDOW_START = datetime.datetime(2026, 12, 21, 6, 0, 0)


def _at(hours: float) -> str:
    return (WINDOW_START + datetime.timedelta(hours=hours)).isoformat() + "Z"


def _health(kind, service, category, spans, problems=(), actions=()):
    """spans are (status, from_hour, to_hour) covering 0..24 of the window."""
    seconds = {"ok": 0, "warning": 0, "error": 0, "unknown": 0}
    for status, start, end in spans:
        seconds[status] += int((end - start) * 3600)
    machines = kind == "machines"
    return {
        "kind": kind,
        "service": "" if machines else service,
        "category": "" if machines else category,
        "title": "Machines" if machines else service,
        **{f"{status}_seconds": value for status, value in seconds.items()},
        "segments": [{"status": status, "start": _at(start), "end": _at(end)} for status, start, end in spans],
        "problems": list(problems),
        "actions": list(actions),
    }


def _health_problem(name, status, start, end, message):
    return {"card_key": name.lower(), "name": name, "status": status,
            "start": _at(start), "end": _at(end), "message": message}


def _action(id, action, status, name, start, end, actor, reason="", machine_ip="", env="", error="", details=""):
    return {"id": id, "action": action, "status": status, "name": name, "start": _at(start), "end": _at(end),
            "actor": actor, "reason": reason, "machine_ip": machine_ip, "systemd_name": name, "env": env,
            "error": error, "details": details}


def fake_health() -> list[dict]:
    """Health History rows as serviceapi /internal/health-window returns them, Machines last."""
    return [
        _health(
            "service", "billing", "ru",
            [("ok", 0, 2.2), ("error", 2.2, 2.87), ("ok", 2.87, 16.5), ("warning", 16.5, 17.7), ("ok", 17.7, 24)],
            problems=[
                _health_problem("⚙️ Payment gateway ping", "error", 2.2, 2.87,
                                "HTTP 502 from gateway.billing.local after 3 retries."),
                _health_problem("⚙️ Queue depth", "warning", 16.5, 17.7, "Queue depth 1 840, limit 1 000."),
            ],
            actions=[
                _action(41, "restart", "failed", "billing-api", 2.3, 2.32, "anna",
                        reason="Gateway ping is red", machine_ip="10.0.4.12", env="prod",
                        error="Agent did not answer within 30s"),
                _action(42, "restart", "done", "billing-api", 2.6, 2.65, "Greeny",
                        reason="Auto restart after a failed manual restart", machine_ip="10.0.4.12", env="prod"),
            ],
        ),
        _health("service", "crm", "ru", [("ok", 0, 24)]),
        _health(
            "service", "notifications", "kz", [("unknown", 0, 24)],
            actions=[
                _action(43, "start", "done", "notifications-worker", 9.0, 9.02, "pavel",
                        reason="Planned start after maintenance", machine_ip="10.0.7.3", env="stage"),
            ],
        ),
        _health(
            "service", "payments", "kz",
            [("ok", 0, 11), ("warning", 11, 11.5), ("ok", 11.5, 24)],
            problems=[_health_problem("⚙️ Batch latency", "warning", 11, 11.5, "p95 4.2s, limit 3s.")],
            actions=[
                _action(44, "stop", "done", "payments-batch", 10.9, 10.95, "ivan",
                        reason="Stuck transfers in batch 88421", machine_ip="10.0.5.8", env="prod"),
                _action(45, "start", "done", "payments-batch", 11.4, 11.45, "ivan",
                        reason="Batch fixed", machine_ip="10.0.5.8", env="prod"),
            ],
        ),
        _health(
            "service", "Отчётность", "ru",
            [("ok", 0, 0.75), ("error", 0.75, 1.5), ("ok", 1.5, 24)],
            problems=[_health_problem("⚙️ Выгрузка в банк", "error", 0.75, 1.5,
                                      "Сервер банка не отвечает. Повтор через 5 минут.")],
        ),
        _health(
            "machines", "", "",
            [("ok", 0, 19.2), ("warning", 19.2, 20), ("ok", 20, 24)],
            problems=[_health_problem("🖥 10.0.4.12 disk", "warning", 19.2, 20, "Disk /var 91% used.")],
        ),
    ]


@pytest.mark.unit
def test_write_sample_daily_report_pdf():
    data = render_pdf(fake_report(), generated_at=GENERATED_AT)
    assert data.startswith(b"%PDF")
    SAMPLE_PDF.parent.mkdir(parents=True, exist_ok=True)
    SAMPLE_PDF.write_bytes(data)
    print(SAMPLE_PDF)
    assert SAMPLE_PDF.is_file()
    assert SAMPLE_PDF.stat().st_size > 1000


@pytest.mark.unit
def test_write_sample_daily_report_html():
    data = render_html(fake_report(), generated_at=GENERATED_AT)
    assert data.startswith(b"<!DOCTYPE html>")
    SAMPLE_HTML.parent.mkdir(parents=True, exist_ok=True)
    SAMPLE_HTML.write_bytes(data)
    print(SAMPLE_HTML)
    assert SAMPLE_HTML.is_file()
    assert SAMPLE_HTML.stat().st_size > 1000
