import base64
import datetime

import pytest
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException

from src.allgreen.serviceapi.backend.usecase.checklist_window import _Auth, check_s2s
from src.allgreen.serviceapi.backend.usecase.health_window import (
    HealthWindowUseCaseImpl,
    collect,
    row_keys,
)

T = datetime.datetime(2026, 12, 22, 6, 0, 0)
START = T - datetime.timedelta(hours=24)
HOUR = 3600


def at(hours: float) -> datetime.datetime:
    """An instant ``hours`` after the window start."""
    return START + datetime.timedelta(hours=hours)


def ev(card, status, hours, message=""):
    return {"card_key": card, "name": card.upper(), "status": status, "message": message, "at": at(hours)}


class _FakeHealth:
    def __init__(self, events: dict, keys: list, machines: bool = False):
        self._events = events
        self._keys = keys
        self._machines = machines
        self.calls = []

    def events(self, service, category, machines, window_start, observed_end):
        self.calls.append((service, category, machines, window_start, observed_end))
        key = "machines" if machines else (service.lower(), category.lower())
        return [row for row in self._events.get(key, []) if row["at"] < observed_end]

    def list_rows(self, window_end):
        return self._keys

    def has_machine_events(self, window_end):
        return self._machines


class _FakeActions:
    def __init__(self, rows: dict, keys: list, broken: set = frozenset()):
        self._rows = rows
        self._keys = keys
        self._broken = broken

    def events(self, service, category, machines, window_start, observed_end):
        if machines:
            return []
        if service in self._broken:
            raise RuntimeError("db gone")
        return self._rows.get((service.lower(), category.lower()), [])

    def list_rows(self, window_start, observed_end):
        return self._keys


class _Logger:
    def __init__(self):
        self.errors = []

    def exception(self, message, *args):
        self.errors.append(message % args)


def _uc(health, actions, password="") -> HealthWindowUseCaseImpl:
    uc = HealthWindowUseCaseImpl.__new__(HealthWindowUseCaseImpl)
    uc.auth = _Auth(username="serviceapi", password=password)
    uc.health_status_repo = health
    uc.deploy_action_repo = actions
    uc._logger = _Logger()
    return uc


def _basic(username, password) -> str:
    return "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode()


@pytest.mark.unit
def test_row_keys_merge_case_and_sort_by_title_then_category():
    keys = row_keys(
        [("crm", "RU"), ("Billing", "kz"), ("billing", "ru"), ("", "ru")],
        [("billing", "RU"), ("auth", "")],
    )
    assert keys == [("auth", ""), ("Billing", "kz"), ("billing", "ru"), ("crm", "ru")]


@pytest.mark.unit
def test_window_bounds_and_whole_window_observed():
    health = _FakeHealth({("billing", "ru"): [ev("a", "ok", -3)]}, [("billing", "ru")])
    body = _uc(health, _FakeActions({}, [])).window("2026-12-22T06:00:00Z")
    assert body["window_start"] == "2026-12-21T06:00:00Z"
    assert body["window_end"] == "2026-12-22T06:00:00Z"
    assert health.calls == [("billing", "ru", False, START, T)]
    row = body["rows"][0]
    assert row["ok_seconds"] == 24 * HOUR
    assert row["unknown_seconds"] == 0
    assert row["segments"] == [{"status": "ok", "start": "2026-12-21T06:00:00Z", "end": "2026-12-22T06:00:00Z"}]


@pytest.mark.unit
def test_ok_carry_in_row_stays_and_carries_its_status():
    health = _FakeHealth({
        ("billing", "ru"): [ev("a", "ok", -30)],
        ("crm", "ru"): [ev("b", "error", -2, "db down"), ev("b", "ok", 1)],
    }, [("billing", "ru"), ("crm", "ru")])
    rows = _uc(health, _FakeActions({}, [])).window("2026-12-22T06:00:00Z")["rows"]
    assert [row["title"] for row in rows] == ["billing", "crm"]
    assert rows[0]["problems"] == [] and rows[0]["actions"] == []
    assert rows[1]["error_seconds"] == HOUR
    assert rows[1]["problems"][0]["start"] == "2026-12-21T06:00:00Z"
    assert rows[1]["problems"][0]["message"] == "db down"


@pytest.mark.unit
def test_gone_carry_in_with_nothing_else_is_dropped():
    health = _FakeHealth({("old", "ru"): [ev("a", "gone", -50)]}, [("old", "ru")])
    assert _uc(health, _FakeActions({}, [])).window("2026-12-22T06:00:00Z")["rows"] == []


@pytest.mark.unit
def test_machines_last_without_actions_and_action_only_service_included():
    health = _FakeHealth({
        "machines": [ev("m1", "warning", 2, "disk 91%"), ev("m1", "ok", 3)],
        ("zeta", "ru"): [ev("z", "ok", -1)],
    }, [("zeta", "ru")], machines=True)
    actions = _FakeActions({
        ("alpha", "kz"): [{"id": 1, "action": "restart", "status": "done", "name": "alpha",
                           "started_at": at(-0.5), "finished_at": at(0.25)}],
    }, [("alpha", "KZ")])
    rows = _uc(health, actions).window("2026-12-22T06:00:00Z")["rows"]
    assert [(row["kind"], row["title"], row["category"]) for row in rows] == [
        ("service", "alpha", "kz"), ("service", "zeta", "ru"), ("machines", "Machines", ""),
    ]
    alpha = rows[0]
    assert alpha["unknown_seconds"] == 24 * HOUR
    assert alpha["actions"][0]["start"] == "2026-12-21T06:00:00Z"
    assert alpha["actions"][0]["end"] == "2026-12-21T06:15:00Z"
    machines = rows[-1]
    assert machines["service"] == "" and machines["actions"] == []
    assert machines["warning_seconds"] == HOUR


@pytest.mark.unit
def test_running_action_is_clipped_to_the_window_end():
    actions = _FakeActions({
        ("billing", "ru"): [
            {"id": 1, "action": "stop", "status": "running", "name": "billing",
             "started_at": at(23.5), "finished_at": None},
            {"id": 2, "action": "start", "status": "done", "name": "billing",
             "started_at": at(24.5), "finished_at": at(25)},
        ],
    }, [("billing", "ru")])
    rows = _uc(_FakeHealth({}, []), actions).window("2026-12-22T06:00:00Z")["rows"]
    assert [(item["id"], item["status"], item["end"]) for item in rows[0]["actions"]] == [
        (1, "running", "2026-12-22T06:00:00Z"),
    ]


@pytest.mark.unit
def test_one_failed_action_load_keeps_the_report():
    health = _FakeHealth({("billing", "ru"): [ev("a", "ok", -1)], ("crm", "ru"): [ev("b", "ok", -1)]},
                         [("billing", "ru"), ("crm", "ru")])
    actions = _FakeActions({("crm", "ru"): [{"id": 3, "action": "restart", "status": "failed", "name": "crm",
                                              "error": "agent down", "started_at": at(2), "finished_at": at(2)}]},
                           [], broken={"billing"})
    logger = _Logger()
    body = collect(row_keys(health.list_rows(T)), False,
                   lambda service, category, machines: health.events(service, category, machines, START, T),
                   lambda service, category: actions.events(service, category, False, START, T),
                   START, T, logger)
    assert [row["title"] for row in body["rows"]] == ["billing", "crm"]
    assert body["rows"][0]["actions"] == []
    assert body["rows"][1]["actions"][0]["error"] == "agent down"
    assert logger.errors == ["deploy actions of billing were not loaded"]


@pytest.mark.unit
def test_s2s_checks_the_basic_pair_only_when_a_password_is_set():
    check_s2s(_Auth(), None)
    auth = _Auth(username="serviceapi", password="secret")
    check_s2s(auth, _basic("serviceapi", "secret"))
    for header in (None, "Bearer x", _basic("serviceapi", "wrong"), _basic("other", "secret")):
        with pytest.raises(CoreException):
            check_s2s(auth, header)
    with pytest.raises(CoreException):
        _uc(_FakeHealth({}, []), _FakeActions({}, []), password="secret").window("", "Bearer x")


@pytest.mark.unit
def test_started_at_rejects_garbage():
    with pytest.raises(CoreException):
        _uc(_FakeHealth({}, []), _FakeActions({}, [])).window("yesterday")
