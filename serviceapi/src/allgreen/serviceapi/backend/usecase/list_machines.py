from dataclasses import dataclass
from typing import Protocol

from src.mybootstrap_core_itskovichanton.utils import calc_parallel, singleton
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException

from src.allgreen.serviceapi.backend.apis.agent import Agent
from src.allgreen.serviceapi.backend.entity.common import MachineInfo, Machine, healthchecks_enabled
from src.allgreen.serviceapi.backend.repo.machine import MachineRepo


@dataclass
class WithMachinesOptions:
    enrich: bool = True
    with_health: bool = True


class ListMachinesUseCase(Protocol):

    def find(self, filter: Machine = None, use_cache=False) -> dict[str, Machine]:
        ...

    def snapshot(self, ip: str = None) -> list[dict]:
        ...

    def reboot(self, ip: str):
        ...


@bean
class ListMachinesUseCaseImpl(ListMachinesUseCase):
    agent: Agent
    machine_repo: MachineRepo

    def find(self, filter: Machine = None, use_cache=False) -> dict[str, Machine]:

        def _get_machine_info(ip):
            try:
                return self.agent.get_machine_info(ip)
            except BaseException as ex:
                return MachineInfo(available=False, ip=ip, connection_error=str(ex))

        machines = [x for x in self.machine_repo.list(filter) if healthchecks_enabled(x)]
        ips = [x.ip for x in machines]
        if use_cache:
            _get_machine_info = singleton()(_get_machine_info)
        machine_infos = calc_parallel(ips, _get_machine_info)

        for machine in machines:
            machine.info = machine_infos[machine.ip]

        return {x.ip: x for x in machines}

    def snapshot(self, ip: str = None) -> list[dict]:
        machines = list(self.machine_repo.list(Machine(ip=ip) if ip else None))
        live = [machine.ip for machine in machines if healthchecks_enabled(machine)]
        probes = calc_parallel(live, self.agent.probe) if live else {}
        return [_public_machine(machine, probes.get(machine.ip) or {}) for machine in machines]

    def reboot(self, ip: str):
        if not ip:
            raise CoreException(message="Machine address is required")
        if not self.machine_repo.get(ip):
            raise CoreException(message="Unknown machine")
        return self.agent.reboot(ip)


def _num(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _volume(raw):
    if not isinstance(raw, dict):
        return None
    total = _num(raw.get("total"))
    used = _num(raw.get("used"))
    available = _num(raw.get("available"))
    if total is None and used is None:
        return None
    return {"total": total, "used": used, "available": available}


def _processes(guttlers):
    if not isinstance(guttlers, dict):
        return []
    rows = guttlers.get("top_cpu")
    if not isinstance(rows, list):
        return []
    out = []
    for row in rows[:5]:
        if not isinstance(row, dict):
            continue
        command = row.get("command") or ""
        if not command:
            continue
        out.append({
            "command": command,
            "user": row.get("user") or "",
            "pid": row.get("pid"),
            "cpu_percent": row.get("cpu_percent"),
            "mem_percent": row.get("mem_percent"),
        })
    return out


def _cpu(raw):
    if not isinstance(raw, dict):
        return None
    full = raw.get("full_info")
    if not isinstance(full, dict) or full.get("error"):
        return None
    load = full.get("load_average") if isinstance(full.get("load_average"), dict) else {}
    return {
        "model": full.get("cpu_model") or "",
        "cores": full.get("cpu_cores"),
        "state": full.get("system_state") or "",
        "temperature_c": full.get("cpu_temperature_celsius") or "",
        "uptime_seconds": _num(full.get("uptime_seconds")),
        "processes": full.get("process_count"),
        "load": {
            "1min": load.get("1min"),
            "5min": load.get("5min"),
            "15min": load.get("15min"),
        },
    }


def _public_machine(machine: Machine, probe: dict) -> dict:
    enabled = healthchecks_enabled(machine)
    body = probe.get("body") if enabled and probe.get("ok") and isinstance(probe.get("body"), dict) else {}
    guttlers = body.get("guttlers") if isinstance(body.get("guttlers"), dict) else {}
    return {
        "ip": machine.ip,
        "name": machine.name or "",
        "description": machine.description or "",
        "env": machine.env or "",
        "category": machine.category or "",
        "agent_port": machine.agent_port,
        "agent_username": machine.agent_username or "",
        "agent_password_set": bool(machine.agent_password),
        "healthcheck_enabled": enabled,
        "reachable": bool(probe.get("ok")) if enabled else False,
        "connection_error": None if (not enabled or probe.get("ok")) else (probe.get("error") or "Agent is unreachable"),
        "hostname": guttlers.get("hostname") or "",
        "ram": _volume(body.get("ram")),
        "disk": _volume(body.get("disk")),
        "cpu": _cpu(body.get("cpu")),
        "processes": _processes(guttlers),
    }
