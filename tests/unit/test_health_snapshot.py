import datetime
from zoneinfo import ZoneInfo

import pytest
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException, ERR_REASON_VALIDATION

from src.allgreen.serviceapi.backend.health_journal import build_journal, day_window
from src.allgreen.serviceapi.backend.usecase.health_snapshot import build_snapshot, render_snapshot, snapshot_format
from src.allgreen.serviceapi.backend.usecase.health_snapshot_content import (
    card_name,
    fmt_duration,
    journal_cards,
    snapshot_filename,
)

DAY = datetime.date(2026, 12, 23)
START, END = day_window(DAY, ZoneInfo("Asia/Bangkok"))
MESSAGE = 'Postgres <timeout> after 30s & "retry" — ошибка подключения'


def at(hours: float) -> datetime.datetime:
    return START + datetime.timedelta(hours=hours)


def journal(**extra) -> dict:
    events = [
        {"card_key": "db", "name": "Database", "status": "ok", "message": "", "at": at(0)},
        {"card_key": "db", "name": "Database", "status": "error", "message": MESSAGE, "at": at(3)},
        {"card_key": "db", "name": "Database", "status": "ok", "message": "", "at": at(4.5)},
        {"card_key": "api", "name": "API latency", "status": "warning", "message": "p95 1.2s", "at": at(8)},
        {"card_key": "api", "name": "API latency", "status": "ok", "message": "", "at": at(9)},
    ]
    body = build_journal(events, START, END, at(12))
    return {"day": DAY.isoformat(), "tz": "Asia/Bangkok", **body, "service": "inn.ru", "category": "",
            "kind": "service", **extra}


@pytest.mark.unit
def test_pdf_snapshot_bytes():
    snapshot = render_snapshot(journal(), "pdf", generated_at="2026-12-23T05:00:00Z")
    assert snapshot.content.startswith(b"%PDF")
    assert snapshot.media_type == "application/pdf"
    assert snapshot.filename == "allgreen-health-inn-ru-2026-12-23.pdf"
    assert snapshot.headers()["Content-Disposition"] == 'attachment; filename="allgreen-health-inn-ru-2026-12-23.pdf"'


@pytest.mark.unit
def test_pdf_snapshot_survives_huge_message():
    body = journal()
    body["problems"][0]["message"] = "line of text\n" * 3000
    assert render_snapshot(body, "pdf").content.startswith(b"%PDF")


@pytest.mark.unit
def test_html_snapshot_is_self_contained_and_interactive():
    snapshot = render_snapshot(journal(), "HTML")
    assert snapshot.media_type == "text/html; charset=utf-8"
    assert snapshot.filename.endswith(".html")
    page = snapshot.content.decode("utf-8")
    assert "inn.ru" in page
    assert "Allgreen health snapshot" in page
    assert "Postgres &lt;timeout&gt; after 30s &amp; &quot;retry&quot; — ошибка подключения" in page
    assert "<timeout>" not in page
    assert 'id="expand-all"' in page and 'id="collapse-all"' in page
    assert "function setAll(open)" in page
    assert 'aria-expanded="false"' in page
    assert "Without problems" in page and "No data" in page
    assert "http://" not in page and "https://" not in page
    assert "<link" not in page and "src=" not in page


def with_actions(running: bool = False) -> dict:
    body = journal()
    body["actions"] = [{
        "id": 7, "action": "restart", "status": "running" if running else "done", "name": "inn.ru",
        "start": f"{at(3.2).isoformat()}Z", "end": f"{at(12 if running else 3.25).isoformat()}Z",
        "actor": "Anna <ops>", "reason": "Healthcheck failed: db <timeout>",
        "machine_ip": "10.0.0.5", "systemd_name": "allgreen__name_inn__env_prod", "env": "prod",
        "error": "", "details": "Unit: allgreen__name_inn__env_prod\nAgent: ok",
    }]
    return body


@pytest.mark.unit
def test_html_snapshot_has_action_cards():
    page = render_snapshot(with_actions(), "html").content.decode("utf-8")
    assert "Problems (" not in page and "Actions (" not in page
    assert ">Restart<" in page
    assert "Anna &lt;ops&gt;" in page and "Anna <ops>" not in page
    assert "Healthcheck failed: db &lt;timeout&gt;" in page
    assert "10.0.0.5" in page and "allgreen__name_inn__env_prod" in page
    assert 'class="problem action"' in page and 'aria-controls="action-body-0"' in page
    assert 'class="action"' in page
    assert page.index("API latency") < page.index("Database") < page.index(">Restart<")
    assert "querySelectorAll('.problem')" in page
    assert "http://" not in page and "https://" not in page
    assert "<link" not in page and "src=" not in page


@pytest.mark.unit
def test_html_snapshot_running_action_ends_now_on_today():
    page = render_snapshot(with_actions(running=True), "html").content.decode("utf-8")
    assert "03:12–now" in page
    assert "Running" in page


@pytest.mark.unit
def test_html_snapshot_without_actions_keeps_one_list():
    page = render_snapshot(journal(), "html").content.decode("utf-8")
    assert "Actions (" not in page
    assert "No restarts, stops, or starts on this day." not in page
    assert 'class="problem action"' not in page
    assert "Database" in page and "API latency" in page


@pytest.mark.unit
def test_html_snapshot_empty_day_says_no_events():
    body = journal()
    body["problems"] = []
    body["actions"] = []
    page = render_snapshot(body, "html").content.decode("utf-8")
    assert "No events on this day." in page


@pytest.mark.unit
def test_journal_cards_newest_end_first():
    cards = journal_cards(with_actions())
    assert [kind for kind, _row in cards] == ["problem", "problem", "action"]
    assert cards[0][1].name == "API latency"
    assert cards[1][1].name == "Database"
    assert cards[2][1].label == "Restart"


@pytest.mark.unit
def test_pdf_snapshot_with_actions():
    assert render_snapshot(with_actions(), "pdf").content.startswith(b"%PDF")
    assert render_snapshot(with_actions(running=True), "pdf").content.startswith(b"%PDF")


@pytest.mark.unit
def test_html_escapes_service_name():
    page = render_snapshot(journal(service="<script>alert(1)</script>"), "html").content.decode("utf-8")
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page


@pytest.mark.unit
def test_machines_snapshot_title_and_filename():
    body = journal(service="", kind="machines")
    assert snapshot_filename(body, "pdf") == "allgreen-health-machines-2026-12-23.pdf"
    page = render_snapshot(body, "html").content.decode("utf-8")
    assert "<h2>Machines</h2>" in page


@pytest.mark.unit
def test_non_ascii_service_gets_safe_filename():
    assert snapshot_filename(journal(service="Касса"), "html") == "allgreen-health-service-2026-12-23.html"


@pytest.mark.unit
@pytest.mark.parametrize("value", ["", "docx", None, "pdf "])
def test_snapshot_format_validation(value):
    if value == "pdf ":
        assert snapshot_format(value) == "pdf"
        return
    with pytest.raises(CoreException) as caught:
        snapshot_format(value)
    assert caught.value.reason == ERR_REASON_VALIDATION


class _FakeHistory:
    def __init__(self):
        self.calls = []

    def __call__(self, args):
        self.calls.append(args)
        body = journal()
        return {key: value for key, value in body.items() if key not in ("service", "category", "kind")}


@pytest.mark.unit
def test_bad_format_rejected_before_loading_journal():
    history = _FakeHistory()
    with pytest.raises(CoreException) as caught:
        build_snapshot(history, {"auth": "Bearer x", "service": "inn.ru", "day": "2026-12-23", "tz": "UTC",
                                 "format": "xml"})
    assert caught.value.reason == ERR_REASON_VALIDATION
    assert history.calls == []


@pytest.mark.unit
def test_snapshot_reuses_service_history():
    history = _FakeHistory()
    args = {"auth": "Bearer x", "service": "inn.ru", "category": "", "day": "2026-12-23",
            "tz": "Asia/Bangkok", "kind": "", "format": "pdf"}
    snapshot = build_snapshot(history, args)
    assert history.calls == [args]
    assert snapshot.filename == "allgreen-health-inn-ru-2026-12-23.pdf"
    assert snapshot.content.startswith(b"%PDF")


@pytest.mark.unit
def test_machines_snapshot_ignores_service_arg():
    snapshot = build_snapshot(_FakeHistory(), {"service": "inn.ru", "day": "2026-12-23", "tz": "Asia/Bangkok",
                                               "kind": "machines", "format": "html"})
    assert snapshot.filename == "allgreen-health-machines-2026-12-23.html"


@pytest.mark.unit
def test_fmt_duration_matches_board():
    assert fmt_duration(0) == "0m"
    assert fmt_duration(45) == "45s"
    assert fmt_duration(5400) == "1h 30m"


@pytest.mark.unit
def test_card_name_strips_leading_emoji():
    assert card_name("⚙️ INN-RU-RU - [HTTP]") == "INN-RU-RU - [HTTP]"
    assert card_name("🖥 MACHINE 1") == "MACHINE 1"
