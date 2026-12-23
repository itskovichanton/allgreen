import datetime
from dataclasses import dataclass

from src.mybootstrap_core_itskovichanton.utils import hashed


@hashed
@dataclass
class PortHealth:
    port: str = None
    listening: bool = None
    process_pid: str = None
    process_cmd: str = None
    cpu_percent: float = None
    mem_percent: float = None
    total_connections: int = None
    connections_by_state: dict = None
    latency_seconds: str = None
    traffic_bytes_in: int = None
    traffic_bytes_out: int = None


@hashed
@dataclass
class User:
    username: str
    id: int
    name: str
    email: str = None
    telegram_username: str = None
    user_role: str = None


@hashed
@dataclass
class Proc:
    pid: int
    cmd: str


@hashed
@dataclass
class CPU:
    stressing_process: Proc = None
    full_info: dict = None

    def used_perc(self):
        return self.full_info["load_per_core"] if self.full_info else -1


@hashed
@dataclass
class MemoryVolume:
    available: int
    used: int
    total: int

    def used_perc(self):
        return self.used / self.total


@hashed
@dataclass
class MachineInfo:
    ip: str = None
    available: bool = False  # machine is reachable
    connection_error: str = None
    ram: MemoryVolume = None  # from free -h
    disk: MemoryVolume = None  # from df -h
    cpu: CPU = None
    guttlers: dict = None


def is_failed(x: dict):
    passed = x.get("passed")
    output = x.get("output")
    return (not passed) and (type(passed) == bool) and (not output.startswith("warning"))


def is_warning(x: dict):
    if is_failed(x):
        return False
    output = x.get("output")
    return output and output.startswith("warning") and (output != "warning:ok")


@hashed
@dataclass
class HealthcheckResult:
    result: dict = None
    service_name: str = None
    time: datetime.datetime = None
    sentry_project_id: int = None
    sentry_key: str = None
    time_treshold_min: int = None
    ignore_by_substr: str = None
    disabled: bool = False

    def is_failed(self) -> bool:
        return "error" in self.result

    def get_fails(self):
        return [x for x in (self.result.get("results") or []) if is_failed(x)]

    def get_warnings(self):
        return [x for x in (self.result.get("results") or []) if is_warning(x)]

    def is_ignored(self, s: str) -> bool:
        if not self.ignore_by_substr:
            return False
        s = s.upper()
        self.ignore_by_substr = self.ignore_by_substr.upper()
        ignore_words = [w.strip() for w in self.ignore_by_substr.split(",")]
        ignore_words.append("CORE")
        return any(w and (w in s) for w in ignore_words)


@hashed
@dataclass
class MachineHealthcheckResult:
    machine: MachineInfo = None
    symtomps: set = None
    time: datetime.datetime = None


@hashed
@dataclass
class Machine:
    ip: str = None
    name: str = None
    env: str = None
    description: str = None
    info: MachineInfo = None
    category: str = None
    agent_port: int = 4001
    agent_username: str = None
    agent_password: str = None
    healthcheck_enabled: bool = True


def healthchecks_enabled(machine: Machine) -> bool:
    return getattr(machine, "healthcheck_enabled", True) is not False


@hashed
@dataclass
class Deploy:
    port: str = None
    metrics_url: str = None
    last_start: datetime.datetime = None
    connection_error: str = None
    port_status: str = None
    pid: str = None
    status: str = None
    active: str = None
    load: str = None
    name: str = None
    systemd_name: str = None
    url: str = None
    internal_url: str = None
    machine: Machine = None
    version: str = None
    author: str = None
    env: str = None
    healthcheck_result: HealthcheckResult = None
    info: dict = None
    port_health: PortHealth = None
    problems_by_syslog: dict = None
    service_type: str = None
    healthcheck_enabled: bool = True

    def get_url(self, protocol=None):
        if not protocol:
            protocol = "http"
        if protocol == "eureka":
            params = {"version": self.version, "env": self.env}
            params = [f"{key}={value}" for key, value in sorted(params.items()) if value]
            params = ",".join(params)
            return f"{protocol}://{self.name}[{params}]"
        host = None
        if self.machine:
            host = self.machine.ip
        if not host:
            host = f"<host_of_[{self.systemd_name}]>"
        return f"{protocol}://{host}:{self.port}"

    def prepare(self):
        self._prepare_creds()
        self.url = self.get_url(protocol="eureka")
        self.internal_url = self.get_url()

    def _prepare_creds(self):
        # 'allgreen__name_reports__env_dev__author_aitskovich__version_master.service'
        if not self.systemd_name:
            self.systemd_name = self.name
        source = ""
        for candidate in (self.name, self.systemd_name):
            text = candidate or ""
            if text.startswith("allgreen__") and text.endswith(".service"):
                source = text
                break
        if source:
            # "allgreen__" is 10 characters. The unit always ends with ".service".
            for kv in source[10:len(source) - 8].split("__"):
                if "_" not in kv:
                    continue
                key, value = kv.split("_", 1)
                if key and value:
                    setattr(self, key, value)

    def get_name(self):
        return f"{self.name}-{self.env}"
