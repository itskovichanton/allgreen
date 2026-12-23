import json
import sys
import threading
import types

import pytest

from src.allgreen.serviceapi.backend.entity.common import Deploy, Machine

_METRICS = "src.mybootstrap_core_itskovichanton.metrics_export"


def _import_healthcheck():
    """metrics_export boots IoC from ./config.yml at import time. A stub stands in only while importing."""
    if _METRICS in sys.modules:
        from src.allgreen.serviceapi.backend.usecase import healthcheck
        return healthcheck
    stub = types.ModuleType(_METRICS)
    stub.MetricsExporter = type("MetricsExporter", (), {})
    stub.prometheus_metric = lambda *args, **kwargs: (lambda fn: fn)
    sys.modules[_METRICS] = stub
    try:
        from src.allgreen.serviceapi.backend.usecase import healthcheck
        return healthcheck
    finally:
        if sys.modules.get(_METRICS) is stub:
            del sys.modules[_METRICS]


healthcheck = _import_healthcheck()


class _Logger:
    def __init__(self):
        self.exceptions = []

    def exception(self, message, *args):
        self.exceptions.append(message % args)


class _LoggerService:
    def __init__(self):
        self.logger = _Logger()
        self.names = []

    def get_file_logger(self, name):
        self.names.append(name)
        return self.logger


def _use_case():
    uc = object.__new__(healthcheck.HealthcheckUseCase)
    uc.logger_service = _LoggerService()
    uc._status_lock = threading.Lock()
    uc._check_statuses = {}
    return uc


def _deploy():
    return Deploy(systemd_name="allgreen__name_example__env_prod__author_test__version_1.service",
                  machine=Machine(ip="127.0.0.1"))


def _results(output):
    return [{"checker": "_server_stats", "passed": True, "output": output}]


def _never(_data):
    raise AssertionError("must not be called")


@pytest.mark.unit
def test_invalid_json_is_logged_and_adds_no_warning_row():
    uc = _use_case()
    results = _results("{not json")

    uc._preprocess_warning_check(_deploy(), results, "_server_stats", _never, _never)

    assert results == _results("{not json"), "a broken payload must not add a warning row"
    assert uc.logger_service.names == ["healthcheck"]
    assert len(uc.logger_service.logger.exceptions) == 1
    assert "_server_stats" in uc.logger_service.logger.exceptions[0]
    assert not any("Traceback" in str(row.get("output")) for row in results)


@pytest.mark.unit
def test_a_failing_problem_checker_is_logged_and_adds_nothing():
    uc = _use_case()
    results = _results(json.dumps({"responses": {}, "time": None}))

    def broken(_data):
        raise KeyError("basic_stats")

    uc._preprocess_warning_check(_deploy(), results, "_server_stats", broken, _never)

    assert len(results) == 1
    assert len(uc.logger_service.logger.exceptions) == 1


@pytest.mark.unit
def test_a_failing_description_is_logged_and_adds_nothing():
    uc = _use_case()
    results = _results(json.dumps({"responses": {}}))

    def broken(_data):
        raise ValueError("cannot describe")

    uc._preprocess_warning_check(_deploy(), results, "_server_stats", lambda _data: True, broken)

    assert len(results) == 1
    assert len(uc.logger_service.logger.exceptions) == 1


@pytest.mark.unit
@pytest.mark.parametrize("results", [
    [],
    [{"checker": "_other", "passed": True, "output": "{}"}],
    _results("null"),
    _results(""),
])
def test_missing_or_null_data_is_skipped_quietly(results):
    uc = _use_case()
    before = list(results)

    uc._preprocess_warning_check(_deploy(), results, "_server_stats", _never, _never)

    assert results == before
    assert uc.logger_service.names == []


@pytest.mark.unit
def test_a_problem_adds_one_failed_warning_row():
    uc = _use_case()
    results = _results(json.dumps({"responses": {"500": 1}}))

    uc._preprocess_warning_check(_deploy(), results, "_server_stats",
                                 lambda _data: True, lambda _data: "API errors")

    assert results[-1] == {"checker": "_server_stats_warning", "passed": False, "output": "warning:API errors"}
    assert any(key.endswith(":_server_stats") for key in uc._check_statuses)
    assert uc.logger_service.logger.exceptions == []


@pytest.mark.unit
def test_no_problem_adds_a_passed_row_and_clears_the_status():
    uc = _use_case()
    deploy = _deploy()
    key = f"warning:{deploy.machine.ip}:{deploy.systemd_name}:_server_stats"
    uc._check_statuses[key] = object()
    results = _results(json.dumps({"responses": {}}))

    uc._preprocess_warning_check(deploy, results, "_server_stats",
                                 lambda _data: False, lambda _data: "no requests yet")

    assert results[-1] == {"checker": "_server_stats_warning", "passed": True, "output": "no requests yet"}
    assert key not in uc._check_statuses
