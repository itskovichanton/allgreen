import datetime
from zoneinfo import ZoneInfo

import pytest

from src.allgreen.serviceapi.backend.health_journal import (
    build_actions,
    build_journal,
    card_status,
    day_window,
    observed_end_for,
)

BANGKOK = ZoneInfo("Asia/Bangkok")
DAY = datetime.date(2026, 12, 23)
# Bangkok is UTC+7: the day runs from 22 Dec 17:00 UTC to 23 Dec 17:00 UTC.
START = datetime.datetime(2026, 12, 22, 17, 0)
END = datetime.datetime(2026, 12, 23, 17, 0)
HOUR = 3600


def at(hours: float) -> datetime.datetime:
    """An instant ``hours`` after local midnight of DAY."""
    return START + datetime.timedelta(hours=hours)


def ev(card, status, hours, name=None, message=""):
    return {"card_key": card, "name": name or card.upper(), "status": status, "message": message, "at": at(hours)}


def bar(journal):
    return [(seg["status"], seg["start"], seg["end"]) for seg in journal["segments"]]


def z(value: datetime.datetime) -> str:
    return value.isoformat() + "Z"


@pytest.mark.unit
def test_day_bounds_in_non_utc_timezone():
    start, end = day_window(DAY, BANGKOK)
    assert start == START
    assert end == END


@pytest.mark.unit
def test_day_bounds_follow_dst():
    start, end = day_window(datetime.date(2026, 3, 29), ZoneInfo("Europe/Berlin"))
    assert start == datetime.datetime(2026, 3, 28, 23, 0)
    assert end == datetime.datetime(2026, 3, 29, 22, 0)


@pytest.mark.unit
def test_observed_end_for_past_today_future():
    assert observed_end_for(START, END, END + datetime.timedelta(days=3)) == END
    assert observed_end_for(START, END, at(5)) == at(5)
    assert observed_end_for(START, END, START - datetime.timedelta(days=1)) == START


@pytest.mark.unit
def test_card_status_warning_wins_like_board():
    assert card_status(True, True) == "warning"
    assert card_status(True, False) == "error"
    assert card_status(False, False) == "ok"


@pytest.mark.unit
def test_carry_in_status_from_before_midnight():
    events = [
        {**ev("a", "error", -2, message="db down")},
        ev("a", "ok", 3),
    ]
    journal = build_journal(events, START, END, END)
    assert bar(journal) == [
        ("error", z(START), z(at(3))),
        ("ok", z(at(3)), z(END)),
    ]
    assert journal["error_seconds"] == 3 * HOUR
    assert journal["ok_seconds"] == 21 * HOUR
    assert journal["unknown_seconds"] == 0
    assert journal["problems"] == [{
        "card_key": "a", "name": "A", "status": "error",
        "start": z(START), "end": z(at(3)), "message": "db down",
    }]


@pytest.mark.unit
def test_error_beats_warning_on_service_bar():
    events = [
        ev("a", "warning", 0),
        ev("b", "ok", 0),
        ev("b", "error", 2),
        ev("b", "ok", 4),
        ev("a", "ok", 6),
    ]
    journal = build_journal(events, START, END, END)
    assert bar(journal) == [
        ("warning", z(START), z(at(2))),
        ("error", z(at(2)), z(at(4))),
        ("warning", z(at(4)), z(at(6))),
        ("ok", z(at(6)), z(END)),
    ]
    assert journal["error_seconds"] == 2 * HOUR
    assert journal["warning_seconds"] == 4 * HOUR
    assert journal["ok_seconds"] == 18 * HOUR
    assert [(p["card_key"], p["status"]) for p in journal["problems"]] == [("a", "warning"), ("b", "error")]


@pytest.mark.unit
def test_unknown_before_first_sample_and_after_now_on_today():
    now = at(10)
    events = [ev("a", "ok", 2), ev("a", "warning", 8)]
    journal = build_journal(events, START, END, now)
    assert journal["observed_end"] == z(now)
    assert bar(journal) == [
        ("unknown", z(START), z(at(2))),
        ("ok", z(at(2)), z(at(8))),
        ("warning", z(at(8)), z(now)),
        ("unknown", z(now), z(END)),
    ]
    assert journal["unknown_seconds"] == (2 + 14) * HOUR
    assert journal["ok_seconds"] == 6 * HOUR
    assert journal["warning_seconds"] == 2 * HOUR
    assert journal["problems"][0]["end"] == z(now)


@pytest.mark.unit
def test_future_day_is_all_unknown():
    journal = build_journal([], START, END, START)
    assert bar(journal) == [("unknown", z(START), z(END))]
    assert journal["unknown_seconds"] == 24 * HOUR
    assert journal["warning_seconds"] == journal["error_seconds"] == journal["ok_seconds"] == 0
    assert journal["problems"] == []


@pytest.mark.unit
def test_problem_intervals_clipped_to_day():
    events = [
        ev("a", "warning", -5, message="slow"),
        ev("a", "ok", 1),
        ev("b", "error", 22, message="down"),
        ev("b", "ok", 30),
    ]
    journal = build_journal(events, START, END, END)
    assert journal["problems"] == [
        {"card_key": "a", "name": "A", "status": "warning", "start": z(START), "end": z(at(1)), "message": "slow"},
        {"card_key": "b", "name": "B", "status": "error", "start": z(at(22)), "end": z(END), "message": "down"},
    ]
    assert journal["segments"][-1] == {"status": "error", "start": z(at(22)), "end": z(END)}


@pytest.mark.unit
def test_gone_card_stops_contributing():
    events = [
        ev("a", "ok", 0),
        ev("b", "error", 0),
        ev("b", "gone", 5),
    ]
    journal = build_journal(events, START, END, END)
    assert bar(journal) == [
        ("error", z(START), z(at(5))),
        ("ok", z(at(5)), z(END)),
    ]
    assert journal["problems"][0]["end"] == z(at(5))


def action(id, started, finished, status="done", kind="restart", **extra):
    return {
        "id": id, "service": "inn", "category": "ru", "name": "inn", "action": kind, "status": status,
        "actor": "greeny", "reason": "Healthcheck failed", "error": "", "details": "Unit: allgreen__name_inn",
        "machine_ip": "10.0.0.5", "systemd_name": "allgreen__name_inn__env_prod", "env": "prod",
        "started_at": at(started) if started is not None else None,
        "finished_at": at(finished) if finished is not None else None,
        **extra,
    }


@pytest.mark.unit
def test_action_overlapping_the_day_is_clipped():
    rows = [
        action(2, 23.9, 24.2, kind="stop"),
        action(1, -0.1, 0.05),
    ]
    actions = build_actions(rows, START, END)
    assert [(a["id"], a["action"], a["start"], a["end"]) for a in actions] == [
        (1, "restart", z(START), z(at(0.05))),
        (2, "stop", z(at(23.9)), z(END)),
    ]
    assert actions[0] == {
        "id": 1, "action": "restart", "status": "done", "name": "inn",
        "start": z(START), "end": z(at(0.05)),
        "actor": "greeny", "reason": "Healthcheck failed", "machine_ip": "10.0.0.5",
        "systemd_name": "allgreen__name_inn__env_prod", "env": "prod", "error": "",
        "details": "Unit: allgreen__name_inn",
    }


@pytest.mark.unit
def test_action_outside_the_day_is_omitted():
    rows = [
        action(1, -3, -2),
        action(2, -1, 0),
        action(3, 25, 26),
        action(4, 5, 5.01),
    ]
    assert [a["id"] for a in build_actions(rows, START, END)] == [4]


@pytest.mark.unit
def test_running_action_ends_at_observed_end():
    now = at(10)
    rows = [action(1, 9.5, None, status="running", kind="start"), action(2, 11, None, status="running")]
    actions = build_actions(rows, START, now)
    assert len(actions) == 1
    assert actions[0]["status"] == "running"
    assert actions[0]["start"] == z(at(9.5))
    assert actions[0]["end"] == z(now)


@pytest.mark.unit
def test_gone_before_midnight_means_unknown_until_card_returns():
    events = [
        ev("a", "error", -3),
        ev("a", "gone", -1),
        ev("a", "ok", 4),
    ]
    journal = build_journal(events, START, END, END)
    assert bar(journal) == [
        ("unknown", z(START), z(at(4))),
        ("ok", z(at(4)), z(END)),
    ]
    assert journal["problems"] == []
