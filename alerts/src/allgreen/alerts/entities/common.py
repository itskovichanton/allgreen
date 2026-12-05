import datetime
from dataclasses import dataclass

from src.mybootstrap_pyauth_itskovichanton.entities import User

USER_PERMISSION_CONTROL_SERVICE = "control_service"
USER_PERMISSION_READ_SERVICE = "read_service"
USER_PERMISSION_READ_DEPLOYS = "read_deploys"
USER_PERMISSION_OPERATE_DEPLOYS = "operate_deploys"
USER_PERMISSION_SERVICE_ACTIONS = "service_actions"

# Same gate as adminapi ExecuteDeployActionUseCase: either permission is enough.
DEPLOY_MUTATE_PERMISSIONS = frozenset({
    USER_PERMISSION_SERVICE_ACTIONS,
    USER_PERMISSION_OPERATE_DEPLOYS,
})


@dataclass
class AuditMsg:
    message: str = None
    hook: dict = None
    time: datetime = None


@dataclass
class SearchServiceQuery:
    query: str = None
    group_id: int = None
    category_id: int = None
    name: str | list | set = None
    id: int = None
    limit: int = None
    short: bool = False


@dataclass
class ServiceGroup:
    id: int = None
    name: str = None


@dataclass
class UserPermission:
    id: int = None
    name: str = None


@dataclass
class UserStatus:
    id: int = None
    name: str = None


@dataclass
class Category:
    id: int = None
    name: str = None
    strid: str = None


@dataclass
class ServiceTeammate:
    account: User = None
    service_role: str = None


@dataclass
class Service:
    id: int = None
    name: str = None
    title: str = None
    group: ServiceGroup = None
    category: Category = None
    created_at: datetime = None
    description: str = None
    repo_url: str = None
    longread: str = None
    tags: str = None
    deploy_name: str = None
    team: list[ServiceTeammate] = None


@dataclass
class Commons:
    service_groups: list[ServiceGroup] = None
    categories: list[Category] = None
    user_statuses: list[UserStatus] = None
    user_permissions: list[UserPermission] = None


@dataclass
class User:
    username: str
    id: int
    name: str
    email: str = None
    telegram_username: str = None
    user_role: str = None


@dataclass
class MemoryVolume:
    available: int = None
    used: int = None
    total: int = None

    def used_perc(self):
        return self.used / self.total


@dataclass
class Proc:
    pid: int
    cmd: str


@dataclass
class CPU:
    stressing_process: Proc = None
    full_info: dict = None

    def used_perc(self):
        return self.full_info["load_per_core"] if self.full_info else -1


@dataclass
class MachineInfo:
    ip: str = None
    available: bool = False  # machine is reachable
    connection_error: str = None
    ram: MemoryVolume = None  # from free -h
    disk: MemoryVolume = None  # from df -h
    cpu: CPU = None
    guttlers: dict = None


@dataclass
class Machine:
    ip: str = None
    name: str = None
    env: str = None
    description: str = None
    info: MachineInfo = None
    category: str = None


@dataclass
class HealthcheckResult:
    result: dict = None
    service_name: str = None
    time: datetime.datetime = None

    def is_failed(self) -> bool:
        return "error" in self.result


@dataclass
class Machine:
    ip: str = None
    name: str = None
    env: str = None
    description: str = None
    info: MachineInfo = None
    category: str = None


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
    service: dict | None = None
    problems_by_syslog: dict = None


@dataclass
class DeployQuery:
    name: str = None
    systemd_name: str = None
    env: str = None


@dataclass
class DeployListing:
    deploys: list[Deploy] = None
    machines: dict[str, Machine] = None
