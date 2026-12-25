import sys
import types

import pytest

from src.allgreen.serviceapi.backend.entity.common import Deploy, HealthcheckResult, Machine


def _import_checklistapp():
    metrics = "src.mybootstrap_core_itskovichanton.metrics_export"
    if metrics in sys.modules:
        from src.allgreen.serviceapi.backend.usecase import checklistapp
        return checklistapp
    stub = types.ModuleType(metrics)
    stub.MetricsExporter = type("MetricsExporter", (), {})
    stub.prometheus_metric = lambda *args, **kwargs: (lambda fn: fn)
    sys.modules[metrics] = stub
    try:
        from src.allgreen.serviceapi.backend.usecase import checklistapp
        return checklistapp
    finally:
        if sys.modules.get(metrics) is stub:
            del sys.modules[metrics]


checklistapp = _import_checklistapp()


def _item(**fields):
    return checklistapp.Item(id="card", name="card", message="", category="kg", **fields)


@pytest.mark.unit
def test_machine_envs_come_from_machines_with_health_checks_on():
    machines = [
        Machine(ip="127.0.0.1", env="prod", healthcheck_enabled=True),
        Machine(ip="203.0.113.10", env="staging", healthcheck_enabled=False),
        Machine(ip="127.0.0.1", env=" Prod ", healthcheck_enabled=None),
    ]

    assert checklistapp._machine_envs(machines) == ["prod"]


@pytest.mark.unit
def test_a_checklist_stays_when_a_visible_card_names_the_same_unit():
    unit = "allgreen__name_example__env_prod__author_itskovich__version_1.service"
    items = [_item(service="example", unit=unit, env="prod")]
    card = {"service": "example", "service_name": unit}

    assert checklistapp._checklist_matches_items(card, items) is True


@pytest.mark.unit
def test_a_checklist_for_a_hidden_machine_is_dropped():
    items = [_item(service="example", unit="allgreen__name_example__env_prod__author_itskovich__version_1.service")]
    card = {
        "service": "cbr-bik",
        "service_name": "allgreen__name_cbr-bik__env_prod__author_aitskovich__version_master.service",
    }

    assert checklistapp._checklist_matches_items(card, items) is False


@pytest.mark.unit
def test_a_cleared_warning_card_is_removed_on_the_next_check():
    uc = object.__new__(checklistapp.CheckListAppBackendUseCase)
    uc._items = {}
    uc._status_lock = __import__("threading").Lock()
    uc._last_status = {}
    uc.health_status_repo = types.SimpleNamespace(record=lambda **kwargs: None, last_statuses=lambda: {})
    unit = "allgreen__name_example__env_prod__author_itskovich__version_1.service"
    deploy = Deploy(name="example", systemd_name=unit, machine=Machine(ip="127.0.0.1", category="kg"))
    warning = checklistapp.Item(
        id=hash(f"deploy-healthcheck:{unit}-_server_stats_warning"),
        name="warning",
        message="warning:slow",
        category="kg",
        service="example",
        unit=unit,
        checker="_server_stats_warning",
        hasWarning=True,
        card_key=f"deploy-healthcheck:{unit}-_server_stats_warning",
    )
    uc._items[warning.id] = warning
    result = HealthcheckResult(service_name=unit, result={"results": [
        {"checker": "_server_stats", "passed": True, "output": "ok"},
    ]})

    uc._drop_stale_warning_cards(deploy, result)

    assert warning.id not in uc._items


@pytest.mark.unit
def test_a_live_warning_card_stays():
    uc = object.__new__(checklistapp.CheckListAppBackendUseCase)
    uc._items = {}
    uc._status_lock = __import__("threading").Lock()
    uc._last_status = {}
    uc.health_status_repo = types.SimpleNamespace(record=lambda **kwargs: None, last_statuses=lambda: {})
    unit = "allgreen__name_example__env_prod__author_itskovich__version_1.service"
    deploy = Deploy(name="example", systemd_name=unit, machine=Machine(ip="127.0.0.1", category="kg"))
    warning = checklistapp.Item(
        id=hash(f"deploy-healthcheck:{unit}-_server_stats_warning"),
        name="warning",
        message="warning:slow",
        category="kg",
        service="example",
        unit=unit,
        checker="_server_stats_warning",
        hasWarning=True,
        card_key=f"deploy-healthcheck:{unit}-_server_stats_warning",
    )
    uc._items[warning.id] = warning
    result = HealthcheckResult(service_name=unit, result={"results": [
        {"checker": "_server_stats_warning", "passed": False, "output": "warning:slow"},
    ]})

    uc._drop_stale_warning_cards(deploy, result)

    assert warning.id in uc._items


def _duty_uc(groups, *, paused=(), ignored=(), notify=None):
    sent = []

    def _notify(service, subject, text, ips, take=None):
        sent.append({"service": service, "subject": subject, "text": text, "ips": ips, "take": take})
        return True if notify is None else notify(service, subject, text, ips, take)

    uc = object.__new__(checklistapp.CheckListAppBackendUseCase)
    uc._items = {}
    uc.checklist_history = types.SimpleNamespace(current=lambda: groups)
    uc.machine_repo = types.SimpleNamespace(list=lambda: [
        types.SimpleNamespace(ip=ip, env="prod", healthcheck_enabled=False) for ip in ignored
    ])
    uc.healthcheck_repo = types.SimpleNamespace(get_disabled_deploys=lambda: list(paused))
    uc.healthcheck_settings = types.SimpleNamespace(
        logger_idle_enabled=lambda: True,
        limit_for=lambda names, key: 10,
    )
    uc.paas_admin = types.SimpleNamespace(list_services=lambda: [], notify_service_duty=_notify)
    return uc, sent


def _error_group(service="fincert"):
    unit = f"allgreen__name_{service}__env_prod__author_itskovich__version_1.service"
    return {
        "service": service,
        "service_name": unit,
        "timezone": "UTC",
        "checklists": [{
            "id": "Checklist",
            "title": "Checklist",
            "steps": [{
                "name": "fids",
                "action": "Get FIDs",
                "status": "error",
                "result": "KeyError: Content-Type",
                "expected_at": "2026-12-26T11:15:00Z",
                "actual_at": "2026-12-26T11:15:00Z",
            }],
        }],
    }


@pytest.mark.unit
def test_duty_watch_notifies_an_error_without_a_board_visit():
    uc, sent = _duty_uc([_error_group()])

    uc._tell_checklist_problems_now(uc._board_for_duty())

    assert len(sent) == 1
    assert sent[0]["service"] == "fincert"
    assert "Get FIDs" in sent[0]["text"]
    assert "KeyError: Content-Type" in sent[0]["text"]


@pytest.mark.unit
def test_duty_watch_skips_waiting_and_success():
    group = _error_group()
    group["checklists"][0]["steps"] = [
        {"name": "wait", "action": "Wait", "status": "waiting"},
        {"name": "ok", "action": "Ok", "status": "success"},
    ]
    uc, sent = _duty_uc([group])

    uc._tell_checklist_problems_now(uc._board_for_duty())

    assert sent == []


@pytest.mark.unit
def test_duty_watch_skips_a_paused_service():
    group = _error_group()
    uc, sent = _duty_uc([group], paused=[group["service_name"]])

    uc._tell_checklist_problems_now(uc._board_for_duty())

    assert sent == []


@pytest.mark.unit
def test_duty_watch_does_not_repeat_the_same_error():
    uc, sent = _duty_uc([_error_group()])

    uc._tell_checklist_problems_now(uc._board_for_duty())
    uc._tell_checklist_problems_now(uc._board_for_duty())

    assert len(sent) == 1
