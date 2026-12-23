import pytest

from src.allgreen.serviceapi.backend.entity.common import Machine
from src.allgreen.serviceapi.backend.usecase.list_machines import ListMachinesUseCaseImpl


class _Repo:
    def __init__(self, machines):
        self.machines = machines
        self.seen = None

    def list(self, filter=None):
        self.seen = filter
        return list(self.machines)


class _Agent:
    def get_machine_info(self, ip):
        raise AssertionError(f"ips() must not probe {ip}")


@pytest.mark.unit
def test_ips_lists_enabled_machines_without_probing():
    repo = _Repo([
        Machine(ip="10.1.2.49", category="ru", healthcheck_enabled=True),
        Machine(ip="10.1.2.50", category="ru", healthcheck_enabled=False),
    ])
    uc = object.__new__(ListMachinesUseCaseImpl)
    uc.machine_repo = repo
    uc.agent = _Agent()

    found = uc.ips(filter=Machine(category="ru"))

    assert found == ["10.1.2.49"]
    assert repo.seen.category == "ru"
