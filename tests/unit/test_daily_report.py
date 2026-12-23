import base64
import datetime
import re

import pytest
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException

from src.allgreen.adminapi.backend.usecase.daily_report_content import (
    due_slot,
    email_html,
    email_subject,
    email_text,
    fmt_duration,
    parse_send_time,
    telegram_caption,
)
from src.allgreen.adminapi.backend.usecase.daily_report_pdf import render_pdf
from src.allgreen.serviceapi.backend.usecase.checklist_window import (
    basic_credentials,
    collect,
    days_to_load,
    parse_started_at,
    tone_of,
    window_bounds,
)

T = datetime.datetime(2026, 12, 22, 6, 0, 0)


def _step(name, status, expected_at="", actual_at=None, action="", result=""):
    return {"name": name, "status": status, "expected_at": expected_at, "actual_at": actual_at,
            "action": action, "result": result}


def _group(service, steps, zone="Asia/Bangkok", checklist="morning"):
    return {"service": service, "service_name": service, "timezone": zone,
            "checklists": [{"id": checklist, "title": "Morning", "steps": steps}]}


@pytest.mark.unit
def test_window_is_the_24_hours_before_the_start():
    start, end = window_bounds(parse_started_at("2026-12-22T06:00:00Z"))
    assert start == datetime.datetime(2026, 12, 21, 6, 0)
    assert end == T


@pytest.mark.unit
def test_started_at_rejects_garbage():
    with pytest.raises(CoreException):
        parse_started_at("yesterday")


@pytest.mark.unit
def test_days_cover_one_extra_date_on_each_side():
    start, end = window_bounds(T)
    assert days_to_load(start, end) == [
        datetime.date(2026, 12, 20), datetime.date(2026, 12, 21),
        datetime.date(2026, 12, 22), datetime.date(2026, 12, 23),
    ]


@pytest.mark.unit
@pytest.mark.parametrize("status,tone", [
    ("error", "error"), ("success", "success"), ("overdue", "overdue"),
    ("waiting", "waiting"), ("done", "waiting"), ("", "waiting"), (None, "waiting"),
])
def test_tone_matches_the_ui(status, tone):
    assert tone_of(status) == tone


@pytest.mark.unit
def test_membership_uses_expected_then_actual_and_end_is_exclusive():
    start, end = window_bounds(T)
    steps = [
        _step("a", "success", "2026-12-21T06:00:00Z"),
        _step("b", "error", "2026-12-22T06:00:00Z"),
        _step("c", "overdue", "2026-12-21T05:59:59Z"),
        _step("d", "success", "", "2026-12-21T12:00:00Z"),
        _step("e", "success", "08:30", "2026-12-22T05:00:00Z"),
        _step("f", "waiting"),
    ]
    report = collect([[_group("billing", steps)]], start, end)
    assert report["totals"]["success"] == 3
    assert report["totals"]["error"] == 0
    assert report["totals"]["overdue"] == 0
    assert report["totals"]["total"] == 3
    assert report["window_start"] == "2026-12-21T06:00:00Z"
    assert report["window_end"] == "2026-12-22T06:00:00Z"


@pytest.mark.unit
def test_same_occurrence_on_two_days_counts_once():
    start, end = window_bounds(T)
    repeat = _step("ping@cron:2026-12-21T10:00:00Z", "error", "2026-12-21T10:00:00Z",
                   action="Ping the bank", result="timeout")
    day_one = [_group("billing", [repeat])]
    day_two = [_group("billing", [dict(repeat)]), _group("crm", [dict(repeat)])]
    report = collect([day_one, day_two], start, end)
    assert report["totals"]["error"] == 2
    assert [item["service"] for item in report["services"]] == ["billing", "crm"]
    assert report["services"][0]["counts"]["error"] == 1
    assert len(report["problems"]) == 2
    problem = report["problems"][0]
    assert problem["step"] == "Ping the bank"
    assert problem["result"] == "timeout"
    assert problem["time"] == "2026-12-21T10:00:00Z"
    assert problem["time_kind"] == "expected"
    assert problem["local_time"] == "2026-12-21 17:00"


@pytest.mark.unit
def test_problems_hold_only_error_and_overdue():
    start, end = window_bounds(T)
    steps = [
        _step("ok", "success", "2026-12-21T09:00:00Z", "2026-12-21T09:01:00Z"),
        _step("late", "overdue", "2026-12-21T11:00:00Z"),
        _step("bad", "error", "2026-12-21T10:00:00Z", "2026-12-21T10:05:00Z"),
        _step("later", "waiting", "2026-12-22T05:00:00Z"),
    ]
    report = collect([[_group("billing", steps)]], start, end)
    assert [(item["tone"], item["step"]) for item in report["problems"]] == [("error", "bad"), ("overdue", "late")]
    assert report["problems"][0]["time"] == "2026-12-21T10:05:00Z"
    assert report["problems"][0]["time_kind"] == "actual"


@pytest.mark.unit
def test_basic_credentials_are_decoded():
    header = "Basic " + base64.b64encode(b"serviceapi:p:w").decode()
    assert basic_credentials(header) == ("serviceapi", "p:w")
    assert basic_credentials("Bearer x") is None
    assert basic_credentials("Basic !!!") is None


def _sample_report(problems: int) -> dict:
    rows = [{
        "tone": "error" if index % 2 else "overdue",
        "service": f"Сервис {index}",
        "service_name": f"svc{index}",
        "checklist": "Morning",
        "step": "Upload the bank statement " * 3,
        "time": "2026-12-21T10:00:00Z",
        "time_kind": "expected",
        "local_time": "2026-12-21 17:00",
        "timezone": "Asia/Bangkok",
        "result": "Connection refused. " * 20,
    } for index in range(problems)]
    return {
        "window_start": "2026-12-21T06:00:00Z",
        "window_end": "2026-12-22T06:00:00Z",
        "totals": {"success": 40, "overdue": 3, "error": 2, "waiting": 1, "total": 46},
        "services": [{"service": "billing", "service_name": "billing", "timezone": "Asia/Bangkok",
                      "counts": {"success": 40, "overdue": 3, "error": 2, "waiting": 1}, "total": 46}],
        "problems": rows,
    }


@pytest.mark.unit
def test_pdf_is_a_pdf_for_a_busy_window_across_pages():
    data = render_pdf(_sample_report(120), generated_at=T)
    assert data.startswith(b"%PDF")
    assert len(re.findall(rb"/Type\s*/Page[^s]", data)) >= 3


@pytest.mark.unit
def test_pdf_for_a_quiet_window():
    quiet = {"window_start": "2026-12-21T06:00:00Z", "window_end": "2026-12-22T06:00:00Z",
             "totals": {"success": 0, "overdue": 0, "error": 0, "waiting": 0, "total": 0},
             "services": [], "problems": []}
    assert render_pdf(quiet).startswith(b"%PDF")


def _health_rows() -> list[dict]:
    segments = [
        {"status": "ok", "start": "2026-12-21T06:00:00Z", "end": "2026-12-21T08:12:00Z"},
        {"status": "error", "start": "2026-12-21T08:12:00Z", "end": "2026-12-21T08:52:00Z"},
        {"status": "ok", "start": "2026-12-21T08:52:00Z", "end": "2026-12-22T06:00:00Z"},
    ]
    return [
        {"kind": "service", "service": "Сервис", "category": "ru", "title": "Сервис",
         "ok_seconds": 23 * 3600 + 20 * 60, "warning_seconds": 0, "error_seconds": 40 * 60, "unknown_seconds": 0,
         "segments": segments,
         "problems": [{"card_key": "c1", "name": "⚙️ Ping", "status": "error", "start": "2026-12-21T08:12:00Z",
                       "end": "2026-12-21T08:52:00Z", "message": "Соединение отклонено"}],
         "actions": [{"id": 1, "action": "restart", "status": "failed", "name": "svc", "start": "2026-12-21T08:20:00Z",
                      "end": "2026-12-21T08:21:00Z", "actor": "anna", "reason": "stuck", "machine_ip": "10.0.0.4",
                      "env": "prod", "error": "agent timeout", "details": "", "systemd_name": "svc"}]},
        {"kind": "machines", "service": "", "category": "", "title": "Machines",
         "ok_seconds": 24 * 3600, "warning_seconds": 0, "error_seconds": 0, "unknown_seconds": 0,
         "segments": [{"status": "ok", "start": "2026-12-21T06:00:00Z", "end": "2026-12-22T06:00:00Z"}],
         "problems": [], "actions": []},
    ]


@pytest.mark.unit
def test_pdf_with_health_rows_and_without_health():
    report = {**_sample_report(2), "health": _health_rows()}
    with_health = render_pdf(report, generated_at=T)
    assert with_health.startswith(b"%PDF")
    without = render_pdf(_sample_report(2), generated_at=T)
    assert without.startswith(b"%PDF")
    assert len(with_health) > len(without)
    assert render_pdf({**_sample_report(0), "health": []}).startswith(b"%PDF")


@pytest.mark.unit
def test_health_summary_line_in_mail_and_telegram():
    report = {**_sample_report(1), "health": _health_rows()}
    line = "1 service and Machines, 1 health problem, 1 action (1 failed)"
    assert line in email_text(report)
    assert line in email_html(report)
    assert line in telegram_caption(report)
    assert "no health history in this window" in email_text(_sample_report(1))


@pytest.mark.unit
@pytest.mark.parametrize("seconds,text", [(0, "0m"), (40, "40s"), (7500, "2h 5m"), (600, "10m")])
def test_duration_matches_the_health_history_ui(seconds, text):
    assert fmt_duration(seconds) == text


@pytest.mark.unit
def test_email_subject_uses_the_utc_date_of_the_window_end():
    assert email_subject(T) == "Allgreen daily report — 22 Dec 2026"
    assert email_subject(datetime.datetime(2027, 1, 5, 0, 0)) == "Allgreen daily report — 5 Jan 2027"


@pytest.mark.unit
def test_email_bodies_carry_counts_and_the_attachment_line():
    report = _sample_report(3)
    text = email_text(report)
    assert "Success: 40" in text and "Problems: 3" in text and "attached as a PDF" in text
    html = email_html(report)
    assert "#1f8a38" in html and ">40<" in html and "attached as a PDF" in html


@pytest.mark.unit
@pytest.mark.parametrize("value,expected", [
    ("06:00", (6, 0)), ("6:05", (6, 5)), ("00:00", (0, 0)), ("23:59", (23, 59)), (" 12:30 ", (12, 30)),
    ("06:00:00", (6, 0)),
    ("", None), (None, None),
])
def test_send_time_parses(value, expected):
    assert parse_send_time(value) == expected


@pytest.mark.unit
@pytest.mark.parametrize("value", ["24:00", "12:60", "noon", "1230", "12:5", "-1:00"])
def test_send_time_rejects_bad_values(value):
    with pytest.raises(CoreException):
        parse_send_time(value)


@pytest.mark.unit
def test_slot_is_due_from_its_minute_until_the_day_ends_and_only_once():
    clock = (6, 0)
    assert due_slot(datetime.datetime(2026, 12, 22, 5, 59), clock, "") is None
    assert due_slot(datetime.datetime(2026, 12, 22, 6, 0, 30), clock, "") == "2026-12-22T06:00Z"
    assert due_slot(datetime.datetime(2026, 12, 22, 6, 0, 45), clock, "2026-12-22T06:00Z") is None
    assert due_slot(datetime.datetime(2026, 12, 22, 14, 0), clock, "2026-12-21T06:00Z") == "2026-12-22T06:00Z"
    assert due_slot(datetime.datetime(2026, 12, 23, 0, 30), clock, "2026-12-21T06:00Z") is None
    assert due_slot(datetime.datetime(2026, 12, 22, 7, 0), None, "") is None
