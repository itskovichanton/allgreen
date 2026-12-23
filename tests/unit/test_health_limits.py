import json

import pytest
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException

from src.allgreen.serviceapi.backend.usecase.logger_cards import logger_idle_card_name, logger_idle_problems
from src.allgreen.serviceapi.backend.usecase.healthcheck_settings import (
    _service_name,
    clean_muted,
    normalize,
    public_view,
    remember_mute,
    row_mutes,
)

FALLBACK = {
    "ignore_dev_deploys": True,
    "ignore_dev_machines": True,
    "server_response_max_time_sec": 6.0,
    "external_urls_response_max_time_sec": 10.0,
    "port_max_latency_seconds": 10.0,
    "checklist_late_tolerance_min": 10.0,
    "check_interval_sec": 300,
    "page_refresh_sec": 10,
    "cpu_used_percent": 98.0,
    "disk_used_percent": 80.0,
    "ram_used_percent": 90.0,
    "logger_idle_checks": True,
}


@pytest.mark.unit
def test_normalize_turns_minutes_into_seconds_and_keeps_limits():
    applied = normalize({
        "check_interval_min": 2,
        "page_refresh_sec": 15,
        "server_response_max_time_sec": 12.5,
        "external_urls_response_max_time_sec": 20,
        "port_max_latency_seconds": 3,
        "cpu_used_percent": 70,
        "disk_used_percent": 60,
        "ram_used_percent": 55,
        "ignore_dev_deploys": False,
        "ignore_dev_machines": "yes",
    }, FALLBACK)
    assert applied["check_interval_sec"] == 120
    assert applied["page_refresh_sec"] == 15
    assert applied["server_response_max_time_sec"] == 12.5
    assert applied["ignore_dev_deploys"] is False
    assert applied["ignore_dev_machines"] is True
    assert applied["logger_idle_checks"] is True
    assert "db_response_max_time_sec" not in applied


@pytest.mark.unit
def test_public_view_hides_worker_seconds_and_database_limit():
    view = public_view(normalize({}, FALLBACK))
    assert view["check_interval_min"] == 5
    assert view["checklist_late_tolerance_min"] == 10.0
    assert "check_interval_sec" not in view
    assert "db_response_max_time_sec" not in view


@pytest.mark.unit
def test_logger_idle_checks_can_be_turned_off():
    applied = normalize({"logger_idle_checks": False}, FALLBACK)
    assert applied["logger_idle_checks"] is False
    assert public_view(applied)["logger_idle_checks"] is False


@pytest.mark.unit
def test_missing_fields_fall_back_to_the_current_values():
    applied = normalize({"page_refresh_sec": 20}, FALLBACK)
    assert applied["page_refresh_sec"] == 20
    assert applied["server_response_max_time_sec"] == 6.0
    assert applied["check_interval_sec"] == 300


@pytest.mark.unit
@pytest.mark.parametrize("body", [
    {"server_response_max_time_sec": 0},
    {"server_response_max_time_sec": "slow"},
    {"cpu_used_percent": 101},
    {"page_refresh_sec": 1},
])
def test_limits_outside_the_range_are_rejected(body):
    with pytest.raises(CoreException):
        normalize(body, FALLBACK)


@pytest.mark.unit
@pytest.mark.parametrize("name,expected", [
    (" Example ", "example"),
    ("EXAMPLE", "example"),
])
def test_service_name_is_trimmed_and_lowered(name, expected):
    assert _service_name(name) == expected


@pytest.mark.unit
@pytest.mark.parametrize("name", ["", "  ", "../example", "a/b", ".", ".."])
def test_unsafe_service_names_are_rejected(name):
    with pytest.raises(CoreException):
        _service_name(name)


@pytest.mark.unit
def test_unit_mute_silences_only_that_deploy():
    rows = remember_mute([], "oktell", "unit-ru", "ru", "_LOGGER_IDLE", tracked=False)
    assert row_mutes(rows[0], "unit-ru", "oktell", "ru", "_logger_idle")
    assert not row_mutes(rows[0], "unit-kz", "oktell", "kz", "_LOGGER_IDLE")


@pytest.mark.unit
def test_region_mute_covers_every_deploy_of_that_check_in_the_region():
    rows = remember_mute([], "oktell", "", "ru", "_LOGGER_IDLE", tracked=False)
    assert row_mutes(rows[0], "unit-ru", "oktell", "ru", "_LOGGER_IDLE")
    assert not row_mutes(rows[0], "unit-kz", "oktell", "kz", "_LOGGER_IDLE")


@pytest.mark.unit
def test_turning_tracking_on_clears_only_that_card():
    rows = remember_mute([], "oktell", "unit-ru", "ru", "_LOGGER_IDLE", False)
    rows = remember_mute(rows, "oktell", "unit-kz", "kz", "_LOGGER_IDLE", False)
    rows = remember_mute(rows, "oktell", "unit-ru", "ru", "_LOGGER_IDLE", True)
    assert rows == [{
        "service": "oktell",
        "unit": "unit-kz",
        "category": "kz",
        "checker": "_LOGGER_IDLE",
    }]


@pytest.mark.unit
def test_logger_idle_card_names_the_logger_that_stopped():
    message = 'warning:{"sql": {"idle_ms": 8895105, "limit_sec": 300, "idle_too_long": true}}\n\nMachine: 10.0.0.8 (cbr)'
    assert logger_idle_card_name("cbr-bik", "ru", "_logger_idle_sql", message) == (
        "⚙️ cbr-bik-ru - Logger 'sql' stopped writing"
    )


def test_logger_idle_problems_skip_loggers_still_writing():
    message = json.dumps({
        "http": {"idle_ms": 41236, "limit_sec": 300, "idle_too_long": False},
        "sql": {"idle_ms": 8895105, "limit_sec": 300, "idle_too_long": True},
    })
    assert [name for name, _row in logger_idle_problems(message)] == ["sql"]


def test_clean_muted_drops_broken_rows():
    assert clean_muted([
        {"service": "Oktell", "unit": "u", "category": "RU", "checker": "_LOGGER_IDLE"},
        {"service": "oktell", "checker": "_LOGGER_IDLE"},
        "nope",
    ]) == [{"service": "oktell", "unit": "u", "category": "ru", "checker": "_LOGGER_IDLE"}]
