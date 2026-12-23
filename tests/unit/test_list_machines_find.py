import threading

import pytest

from src.allgreen.serviceapi.backend.entity.common import Machine, MachineInfo
from src.allgreen.serviceapi.backend.usecase.list_machines import ListMachinesUseCaseImpl


class _Repo:
    def __init__(self, machines):
        self.machines = machines
        self.seen = None

    def list(self, filter=None):
        self.seen = filter
        return list(self.machines)


class _Agent:
    """Records probed addresses. Nothing is contacted."""

    def __init__(self, fail=()):
        self.fail = set(fail)
        self.probed = []
        self._lock = threading.Lock()

    def get_machine_info(self, ip):
        with self._lock:
            self.probed.append(ip)
        if ip in self.fail:
            raise ConnectionError("connection refused")
        return MachineInfo(ip=ip, available=True)


def _use_case(machines, agent):
    uc = object.__new__(ListMachinesUseCaseImpl)
    uc.machine_repo = _Repo(machines)
    uc.agent = agent
    return uc


@pytest.mark.unit
def test_find_skips_machines_with_health_checks_off_and_never_probes_them():
    agent = _Agent()
    uc = _use_case([
        Machine(ip="127.0.0.1", env="prod", healthcheck_enabled=True),
        Machine(ip="203.0.113.49", env="prod", healthcheck_enabled=False),
        Machine(ip="203.0.113.102", env="prod", healthcheck_enabled=False),
    ], agent)

    found = uc.find(filter=Machine(env="prod"))

    assert list(found) == ["127.0.0.1"]
    assert agent.probed == ["127.0.0.1"], "machines with health checks off must not be probed"
    assert found["127.0.0.1"].info.available is True
    assert uc.machine_repo.seen.env == "prod"


@pytest.mark.unit
def test_find_with_every_machine_off_probes_nothing():
    agent = _Agent()
    uc = _use_case([Machine(ip="203.0.113.18", healthcheck_enabled=False)], agent)

    assert uc.find() == {}
    assert agent.probed == []


@pytest.mark.unit
def test_find_keeps_a_failed_probe_as_unavailable():
    agent = _Agent(fail={"127.0.0.1"})
    uc = _use_case([Machine(ip="127.0.0.1")], agent)

    found = uc.find()

    info = found["127.0.0.1"].info
    assert info.available is False
    assert "connection refused" in info.connection_error


@pytest.mark.unit
def test_find_treats_a_missing_flag_as_enabled():
    agent = _Agent()
    uc = _use_case([Machine(ip="127.0.0.1", healthcheck_enabled=None)], agent)

    assert list(uc.find()) == ["127.0.0.1"]
    assert agent.probed == ["127.0.0.1"]
