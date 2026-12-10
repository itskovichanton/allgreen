import pytest
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException

from src.allgreen.serviceapi.backend.usecase.healthcheck_settings import (
    _service_name,
    normalize,
    public_view,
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
    assert "db_response_max_time_sec" not in applied


@pytest.mark.unit
def test_public_view_hides_worker_seconds_and_database_limit():
    view = public_view(normalize({}, FALLBACK))
    assert view["check_interval_min"] == 5
    assert view["checklist_late_tolerance_min"] == 10.0
    assert "check_interval_sec" not in view
    assert "db_response_max_time_sec" not in view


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
