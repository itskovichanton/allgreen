import datetime
from dataclasses import dataclass

from src.mybootstrap_pyauth_itskovichanton.entities import User

USER_PERMISSION_CONTROL_SERVICE = "control_service"
USER_PERMISSION_READ_SERVICE = "read_service"
USER_PERMISSION_READ_DEPLOYS = "read_deploys"
USER_PERMISSION_OPERATE_DEPLOYS = "operate_deploys"
USER_PERMISSION_SERVICE_ACTIONS = "service_actions"
USER_PERMISSION_USER_READ = "user_read"
USER_PERMISSION_USER_CU = "user_cu"
USER_PERMISSION_USER_DELETE = "user_delete"
USER_PERMISSION_READ_HEALTH = "read_health"
USER_PERMISSION_LINKS_HEALTH = "links_health"
USER_PERMISSION_SERVICE_ADMINUI = "service_adminui"
USER_PERMISSION_SERVICE_EDIT = "service_edit"
USER_PERMISSION_EDIT_SERVICE_TEAMS = "edit_service_teams"
USER_PERMISSION_AVATAR_SET_OTHERS = "avatar_set_others"
USER_PERMISSION_MACHINE_OPERATOR = "machine_operator"
USER_PERMISSION_EDIT_LINK_NODES = "edit_link_nodes"
USER_PERMISSION_TAKE_MACHINE_DUTY = "take_machine_duty"
USER_PERMISSION_ASSIGN_MACHINE_DUTY = "assign_machine_duty"
USER_PERMISSION_TAKE_SERVICE_DUTY = "take_service_duty"
USER_PERMISSION_ASSIGN_SERVICE_DUTY = "assign_service_duty"

# The services and links pages are in the nav for every signed-in account.
# read_deploys and read_service were only ever granted to admin, so a normal
# account was refused and the UI treated that refusal as a signed-out session.
CATALOG_READ_PERMISSIONS = (
    USER_PERMISSION_READ_DEPLOYS,
    USER_PERMISSION_READ_SERVICE,
    USER_PERMISSION_SERVICE_ACTIONS,
    USER_PERMISSION_USER_READ,
    USER_PERMISSION_USER_CU,
    USER_PERMISSION_USER_DELETE,
    USER_PERMISSION_READ_HEALTH,
    USER_PERMISSION_LINKS_HEALTH,
    USER_PERMISSION_SERVICE_EDIT,
    USER_PERMISSION_EDIT_SERVICE_TEAMS,
    USER_PERMISSION_AVATAR_SET_OTHERS,
    USER_PERMISSION_MACHINE_OPERATOR,
)

# These names are not checkboxes. Saving an account that can do anything
# in the form also stores them, so sign-in and the service list succeed.
LEGACY_APP_PERMISSIONS = (
    USER_PERMISSION_READ_DEPLOYS,
    USER_PERMISSION_READ_SERVICE,
    USER_PERMISSION_SERVICE_ADMINUI,
)
LEGACY_ACTION_PERMISSIONS = (
    USER_PERMISSION_OPERATE_DEPLOYS,
    USER_PERMISSION_CONTROL_SERVICE,
)

MANAGED_USER_PERMISSIONS = (
    USER_PERMISSION_SERVICE_ACTIONS,
    USER_PERMISSION_USER_READ,
    USER_PERMISSION_USER_CU,
    USER_PERMISSION_USER_DELETE,
    USER_PERMISSION_READ_HEALTH,
    USER_PERMISSION_LINKS_HEALTH,
    USER_PERMISSION_SERVICE_EDIT,
    USER_PERMISSION_EDIT_SERVICE_TEAMS,
    USER_PERMISSION_AVATAR_SET_OTHERS,
    USER_PERMISSION_MACHINE_OPERATOR,
    USER_PERMISSION_EDIT_LINK_NODES,
    USER_PERMISSION_TAKE_MACHINE_DUTY,
    USER_PERMISSION_ASSIGN_MACHINE_DUTY,
    USER_PERMISSION_TAKE_SERVICE_DUTY,
    USER_PERMISSION_ASSIGN_SERVICE_DUTY,
)


@dataclass
class AuditMsg:
    message: str = None
    hook: dict = None
    time: datetime = None


@dataclass
class QuickAccess:
    pin: str = None
    user: int = None
    updated_at: datetime = None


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
class UserProfile:
    id: int = None
    username: str = None
    name: str = None
    role: str = None
    email: str = None
    additional_contact: str = None
    telegram_username: str = None


@dataclass
class ServiceTeammate:
    account: User = None
    service_role: str = None
    email: str = None
    additional_contact: str = None
    telegram_username: str = None
    has_avatar: bool = False
    on_duty: bool = False
    duty_role: str = ""
    can_take_duty: bool = False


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
    tags: list[str] = None
    deploy_name: str = None
    team: list[ServiceTeammate] = None
    duty: dict = None
    info_synced_at: datetime.datetime = None
    contacts: list[dict] = None
    workgroups: list[dict] = None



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
class MemoryVolume:
    available: int
    used: int
    total: int

    def used_perc(self):
        return self.used / self.total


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
    service_type: str = None
    healthcheck_enabled: bool = True


@dataclass
class DeployQuery:
    name: str = None
    systemd_name: str = None
    env: str = None


@dataclass
class DeployListing:
    deploys: list[Deploy] = None
    machines: dict[str, Machine] = None
    envs: list[str] = None
