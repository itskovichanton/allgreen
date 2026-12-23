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

    def ips(self, filter: Machine = None) -> list[str]:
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

    def ips(self, filter: Machine = None) -> list[str]:
        """Machine addresses only. Health checks use this when they do not need a live probe."""
        return [machine.ip for machine in self.machine_repo.list(filter) if healthchecks_enabled(machine)]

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


def _float(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def _volume(raw):
    if not isinstance(raw, dict):
        return None
    total = _num(raw.get("total"))
    used = _num(raw.get("used"))
    available = _num(raw.get("available"))
    if total is None and used is None:
        return None
    return {"total": total, "used": used, "available": available}


def _span(total, free):
    total_n = _num(total)
    free_n = _num(free)
    if total_n is None:
        return None
    used = None if free_n is None else max(0, total_n - free_n)
    return {"total": total_n, "used": used, "available": free_n}


def _memory(full):
    """Used memory from MemAvailable, so the page cache is not counted as pressure."""
    if not isinstance(full, dict):
        return None
    mem = full.get("memory")
    if not isinstance(mem, dict):
        return None
    return _span(mem.get("mem_total_kb"), mem.get("mem_available_kb"))


def _swap(full):
    if not isinstance(full, dict):
        return None
    mem = full.get("memory")
    if not isinstance(mem, dict):
        return None
    total = _num(mem.get("swap_total_kb"))
    if total is None:
        return None
    free = _num(mem.get("swap_free_kb"))
    if total <= 0:
        used = 0
    elif free is None:
        used = None
    else:
        used = max(0, total - free)
    return {"total": total, "used": used, "available": free}


def _full(raw):
    if not isinstance(raw, dict):
        return None
    full = raw.get("full_info")
    if not isinstance(full, dict) or full.get("error"):
        return None
    return full


def _cpu_percent(full):
    per_core = _float(full.get("load_per_core"))
    if per_core is None:
        load = full.get("load_average") if isinstance(full.get("load_average"), dict) else {}
        cores = _float(full.get("cpu_cores"))
        one = _float((load or {}).get("1min"))
        if one is not None and cores:
            per_core = one / cores
    if per_core is None:
        return None
    return round(per_core * 100, 1)


def _top(guttlers, key, fields, limit=8):
    if not isinstance(guttlers, dict):
        return []
    rows = guttlers.get(key)
    if not isinstance(rows, list):
        return []
    out = []
    for row in rows[:limit]:
        if not isinstance(row, dict):
            continue
        command = row.get("command") or ""
        if not command:
            continue
        item = {"command": command}
        for name in fields:
            if name == "command":
                continue
            value = row.get(name)
            item[name] = value or "" if name == "user" else value
        out.append(item)
    return out


def _processes(guttlers):
    return _top(guttlers, "top_cpu", ("command", "user", "pid", "cpu_percent", "mem_percent"))


def _memory_hogs(guttlers):
    return _top(guttlers, "top_memory", ("command", "user", "pid", "cpu_percent", "mem_percent"))


def _connections(guttlers):
    return _top(guttlers, "top_network", ("command", "pid", "connections"))


def _traffic(full):
    if not isinstance(full, dict):
        return None
    net = full.get("network")
    if not isinstance(net, dict):
        return None
    rx = _num(net.get("rx_bytes"))
    tx = _num(net.get("tx_bytes"))
    if rx is None and tx is None:
        return None
    return {"rx_bytes": rx, "tx_bytes": tx}


def _cpu(raw):
    full = _full(raw)
    if not full:
        return None
    load = full.get("load_average") if isinstance(full.get("load_average"), dict) else {}
    return {
        "model": full.get("cpu_model") or "",
        "cores": full.get("cpu_cores"),
        "state": full.get("system_state") or "",
        "percent": _cpu_percent(full),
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
    full = _full(body.get("cpu"))
    ram = _memory(full) or _volume(body.get("ram"))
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
        "sampled_at": guttlers.get("timestamp") or "",
        "ram": ram,
        "swap": _swap(full),
        "disk": _volume(body.get("disk")),
        "cpu": _cpu(body.get("cpu")),
        "network": _traffic(full),
        "processes": _processes(guttlers),
        "memory_hogs": _memory_hogs(guttlers),
        "connections": _connections(guttlers),
    }
