import threading

import pytest

from src.allgreen.serviceapi.backend.entity.common import Deploy, Machine
from src.allgreen.serviceapi.backend.usecase.deploy_action_recorder import (
    DeployActionRecorderImpl, catalog_name_from_unit,
)

UNIT = "allgreen__name_inn__env_prod__author_x__version_master"


class _Repo:
    def __init__(self):
        self.rows = {}
        self.next_id = 1

    def begin(self, **row):
        id = self.next_id
        self.next_id += 1
        self.rows[id] = {**row, "status": "running", "error": "", "finished_at": None}
        return id

    def finish(self, id, status, error="", details="", finished_at=None):
        self.rows[id].update(status=status, error=error, finished_at=finished_at)
        if details:
            self.rows[id]["details"] = details

    def insert_finished(self, **row):
        id = self.next_id
        self.next_id += 1
        self.rows[id] = dict(row)
        return id

    def latest_running(self, systemd_name, action):
        ids = [id for id, row in self.rows.items()
               if row["systemd_name"] == systemd_name and row["action"] == action and row["status"] == "running"]
        return max(ids) if ids else None


class _Logger:
    def exception(self, *args):
        raise AssertionError(args)


def recorder() -> tuple[DeployActionRecorderImpl, _Repo]:
    repo = _Repo()
    impl = DeployActionRecorderImpl.__new__(DeployActionRecorderImpl)
    impl.repo = repo
    impl._lock = threading.Lock()
    impl._open = {}
    impl._closed = set()
    impl._logger = _Logger()
    return impl, repo


def deploy() -> tuple[Deploy, Machine]:
    machine = Machine(ip="10.0.0.5", name="app-1", category="ru", env="prod")
    return Deploy(name="inn", systemd_name=UNIT, env="prod", machine=machine), machine


@pytest.mark.unit
def test_catalog_name_from_unit():
    assert catalog_name_from_unit(UNIT + ".service") == "inn"
    assert catalog_name_from_unit("nginx") == ""


@pytest.mark.unit
def test_started_then_done_closes_the_same_row():
    impl, repo = recorder()
    d, m = deploy()
    impl.on_deploy_action(d, "restart", m, "started", actor="greeny", reason="Healthcheck failed", action_id="a1")
    impl.on_deploy_action(d, "restart", m, "done", actor="greeny", reason="Healthcheck failed", action_id="a1",
                          result="ok")
    assert len(repo.rows) == 1
    row = repo.rows[1]
    assert row["status"] == "done"
    assert row["finished_at"] is not None
    assert (row["service"], row["category"], row["name"], row["env"]) == ("inn", "ru", "inn", "prod")
    assert (row["actor"], row["reason"], row["machine_ip"]) == ("greeny", "Healthcheck failed", "10.0.0.5")
    assert "Agent: ok" in row["details"] and f"Unit: {UNIT}" in row["details"]


@pytest.mark.unit
def test_done_before_started_stores_one_finished_row():
    impl, repo = recorder()
    d, m = deploy()
    impl.on_deploy_action(d, "start", m, "failed", action_id="a2", err=RuntimeError("unit is masked"))
    impl.on_deploy_action(d, "start", m, "started", action_id="a2")
    assert len(repo.rows) == 1
    row = repo.rows[1]
    assert row["status"] == "failed"
    assert row["error"] == "unit is masked"
    assert row["actor"] == "unknown"
    assert row["reason"] == "Manual start"


@pytest.mark.unit
def test_done_without_action_id_closes_latest_running_row():
    impl, repo = recorder()
    d, m = deploy()
    impl.on_deploy_action(d, "stop", m, "started", actor="anna", reason="Manual stop from Telegram")
    impl.on_deploy_action(d, "stop", m, "done", actor="anna", reason="Manual stop from Telegram")
    assert [row["status"] for row in repo.rows.values()] == ["done"]
