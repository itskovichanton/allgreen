import base64
import datetime
import re

import pytest
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException

from src.allgreen.adminapi.backend.usecase import daily_report
from src.allgreen.adminapi.backend.usecase.daily_report_content import (
    SECTIONS,
    due_slot,
    email_html,
    email_subject,
    email_text,
    fmt_duration,
    html_filename,
    parse_formats,
    parse_sections,
    parse_send_time,
    pdf_filename,
    stored_formats,
    stored_sections,
    telegram_caption,
)
from src.allgreen.adminapi.backend.usecase.daily_report_html import render_html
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
def test_default_formats_and_sections():
    for missing in (None, "", "[]", "not json", '{"pdf": 1}', '["doc"]'):
        assert stored_formats(missing) == ["pdf"]
        assert stored_sections(missing) == list(SECTIONS)
    assert stored_formats('["html", "pdf"]') == ["pdf", "html"]
    assert stored_sections('["health", "checklists"]') == ["checklists", "health"]
    assert SECTIONS == ("checklists", "checklist_problems", "by_service", "health")


@pytest.mark.unit
def test_save_validation_needs_one_format_and_one_section():
    assert parse_formats(["HTML", "pdf", "pdf"]) == ["pdf", "html"]
    assert parse_sections(["health"]) == ["health"]
    for bad in ([], "pdf", None, ["doc"]):
        with pytest.raises(CoreException):
            parse_formats(bad)
    for bad in ([], "health", None, ["charts"]):
        with pytest.raises(CoreException):
            parse_sections(bad)


def _pdf_text(data: bytes) -> str:
    PyPDF2 = pytest.importorskip("PyPDF2")
    import io
    return "\n".join(page.extract_text() for page in PyPDF2.PdfReader(io.BytesIO(data)).pages)


def _titles(report: dict) -> list[str]:
    return ["Checklists", f"Problems ({len(report['problems'])})", "By service", "Health and actions",
            "Сервис · ru", "Machines"]


@pytest.mark.unit
def test_html_is_html_with_the_same_section_titles_as_the_pdf():
    report = {**_sample_report(2), "health": _health_rows()}
    page = render_html(report, generated_at=T)
    assert page.startswith(b"<!DOCTYPE html>") and page.rstrip().endswith(b"</html>")
    html = page.decode("utf-8")
    text = _pdf_text(render_pdf(report, generated_at=T))
    for title in _titles(report):
        assert title in text, title
        assert title in html, title
    assert "#5d7364" in html and "<svg" in html and "http" not in html.replace('lang="en"', "")
    assert "Соединение отклонено" in html and "agent timeout" in html
    assert "21 Dec 2026 06:00 — 22 Dec 2026 06:00 UTC" in html and "Generated 22 Dec 2026 06:00 UTC." in html
    assert 'details class="block"' in html and 'class="scroll"' in html
    assert "Expand all" in html and "Collapse all" in html and 'class="problem"' in html


@pytest.mark.unit
@pytest.mark.parametrize("off,gone", [
    ("by_service", "By service"),
    ("health", "Health and actions"),
    ("checklists", "checklist steps in this window"),
    ("checklist_problems", "Сервис 1"),
])
def test_pdf_and_html_omit_a_disabled_section(off, gone):
    report = {**_sample_report(2), "health": _health_rows()}
    sections = [item for item in SECTIONS if item != off]
    assert gone in _pdf_text(render_pdf(report, sections=list(SECTIONS)))
    assert gone not in _pdf_text(render_pdf(report, sections=sections))
    assert gone in render_html(report, sections=list(SECTIONS)).decode()
    assert gone not in render_html(report, sections=sections).decode()


@pytest.mark.unit
def test_sub_sections_name_the_checklists_when_their_heading_is_off():
    report = _sample_report(1)
    html = render_html(report, sections=["checklist_problems", "by_service"]).decode()
    assert "Checklist problems (1)" in html and "Checklists by service" in html
    assert "Checklists by service" in _pdf_text(render_pdf(report, sections=["by_service"]))


@pytest.mark.unit
def test_letters_name_the_attached_formats_and_only_enabled_sections():
    report = {**_sample_report(3), "health": _health_rows()}
    assert "attached as PDF and HTML files" in email_text(report, formats=["pdf", "html"])
    assert "attached as PDF and HTML files" in email_html(report, formats=["html", "pdf"])
    assert "attached as an HTML file" in email_text(report, formats=["html"])
    assert "attached as a PDF file" in email_text(report, formats=["pdf"])
    assert "Details are in the PDF and HTML files." in telegram_caption(report, formats=["pdf", "html"])
    assert "Details are in the HTML file." in telegram_caption(report, formats=["html"])
    only_health = ["health"]
    text = email_text(report, sections=only_health)
    assert "Success:" not in text and "Problems:" not in text and "Health and actions:" in text
    caption = telegram_caption(report, sections=only_health)
    assert "Checklists:" not in caption and "Problems:" not in caption and "Health and actions:" in caption
    html = email_html(report, sections=["checklists"])
    assert ">40<" in html and "Health and actions" not in html and "checklist problem" not in html


@pytest.mark.unit
def test_filenames_sit_next_to_each_other():
    assert pdf_filename(T) == "allgreen-daily-report-2026-12-22.pdf"
    assert html_filename(T) == "allgreen-daily-report-2026-12-22.html"


class _Logger:
    def exception(self, *args, **kwargs):
        pass


class _Alerts:
    def __init__(self, fail_names=()):
        self.fail_names = set(fail_names)
        self.calls = []

    def dm_document(self, chat_id, caption, filename, data):
        self.calls.append((chat_id, caption, filename))
        if filename in self.fail_names:
            return {"ok": False, "error": "too big"}
        return {"ok": True}


class _User:
    def __init__(self, id, chat_id):
        self.id = id
        self.name = f"user{id}"
        self.username = f"user{id}"
        self.telegram_chat_id = chat_id


def _use_case(alerts=None):
    uc = object.__new__(daily_report.DailyReportUseCaseImpl)
    uc.alerts_api = alerts or _Alerts()
    uc._logger = _Logger()
    return uc


@pytest.mark.unit
def test_build_makes_only_the_enabled_formats_and_survives_one_failure(monkeypatch):
    report = {**_sample_report(1), "health": _health_rows()}
    uc = _use_case()
    failed = []
    built = uc._build(report, T, T, ["html"], list(SECTIONS), failed)
    assert list(built) == ["html"] and built["html"][0].endswith(".html") and built["html"][2] == "text/html"
    monkeypatch.setattr(daily_report, "render_pdf", lambda *a, **k: (_ for _ in ()).throw(ValueError("boom")))
    built = uc._build(report, T, T, ["pdf", "html"], list(SECTIONS), failed)
    assert list(built) == ["html"]
    assert failed and failed[0]["channel"] == "PDF" and "boom" in failed[0]["error"]


@pytest.mark.unit
def test_telegram_sends_each_file_and_counts_a_partial_delivery():
    files = [("r.pdf", b"%PDF", "application/pdf"), ("r.html", b"<html>", "text/html")]
    alerts = _Alerts(fail_names={"r.html"})
    uc = _use_case(alerts)
    failed = []
    sent = uc._telegram([_User(1, 10), _User(2, None)], _sample_report(1), files, None, ["pdf", "html"], failed)
    assert sent == 1
    assert [call[2] for call in alerts.calls] == ["r.pdf", "r.html"]
    assert alerts.calls[0][1].startswith("Allgreen daily report") and alerts.calls[1][1] == "r.html"
    assert failed == [{"user_id": 1, "name": "user1", "channel": "telegram", "file": "r.html", "error": "too big"}]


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
