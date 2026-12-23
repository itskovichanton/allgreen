from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from retrying import retry
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_fastapi_itskovichanton.utils import parse_response
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException

from src.allgreen.serviceapi.backend.entity.common import MachineInfo, Deploy, PortHealth
from src.allgreen.serviceapi.backend.repo.machine import MachineRepo

ERR_REASON_AGENT_ENDPOINT_MISSING = "AGENT_ENDPOINT_MISSING"


@dataclass
class _Config:
    username: str
    password: str
    # Used only when the machine row has no agent_port.
    port: int = 4001


def _worth_retry(ex: BaseException) -> bool:
    """A down agent should fail once. Retrying a timeout doubles the page wait."""
    text = str(ex).lower()
    if "connection refused" in text or "timed out" in text or "timeout" in text:
        return False
    return True


class Agent(Protocol):

    def get_machine_info(self, ip: str) -> MachineInfo:
        ...

    def get_deploy_status(self, ip: str, service: str) -> Deploy:
        ...

    def get_deploys(self, ip: str, service: str) -> list[Deploy]:
        ...

    def restart_service(self, ip: str, service: str):
        ...

    def stop_service(self, ip: str, service: str):
        ...

    def start_service(self, ip: str, service: str):
        """Raises CoreException(reason=ERR_REASON_AGENT_ENDPOINT_MISSING) on agents without /start_service."""
        ...

    def get_port_health(self, ip: str, port: int) -> PortHealth:
        ...

    def analyze_syslog(self, ip: str, service: str):
        ...

    def probe(self, ip: str) -> dict:
        ...

    def reboot(self, ip: str):
        ...


def _prepare_port_health(p: PortHealth):
    if p.cpu_percent:
        p.cpu_percent = float(str(p.cpu_percent).replace("%", "").strip())
    if p.mem_percent:
        p.mem_percent = float(str(p.mem_percent).replace("%", "").strip())
    if p.process_cmd:
        p.process_cmd = " ".join(p.process_cmd.split()[3:])
    if p.total_connections:
        p.total_connections = int(p.total_connections)
    if p.traffic_bytes_in:
        p.traffic_bytes_in = int(p.traffic_bytes_in)
    if p.traffic_bytes_out:
        p.traffic_bytes_out = int(p.traffic_bytes_out)
    if p.latency_seconds:
        p.latency_seconds = float(p.latency_seconds.replace("s", ""))


@bean(config=("agent", _Config))
class AgentImpl(Agent):
    logger_service: LoggerService
    machine_repo: MachineRepo

    def init(self, **kwargs):
        self._session = self.logger_service.get_logged_session("agent")
        self._session.auth = (self.config.username, self.config.password)
        self._session.timeout = 5

    def _credentials(self, ip: str) -> tuple[str, str]:
        machine = self.machine_repo.get(ip) if ip else None
        username = (getattr(machine, "agent_username", None) or "").strip() or self.config.username
        password = getattr(machine, "agent_password", None)
        if password is None or str(password) == "":
            password = self.config.password
        return username, str(password)

    @retry(wait_fixed=1000, stop_max_attempt_number=2, retry_on_exception=_worth_retry)
    def get_deploys(self, ip: str, service: str) -> list[Deploy]:
        r: list[Deploy] = self._call(ip, cl=list[Deploy], endpoint="find_services", service=service)
        for s in r:
            s.systemd_name = s.name
            if s.port:
                s.port = str(s.port)
            if s.port_health:
                _prepare_port_health(s.port_health)
            if s.port and len(s.port) > 5:
                s.port = ""
        r = [d for d in r if d.load != "not-found" and d.systemd_name and d.systemd_name.startswith("allgreen__")]
        for d in r:
            d.prepare()
        return r

    @retry(wait_fixed=10000, stop_max_attempt_number=5)
    def get_machine_info(self, ip: str) -> MachineInfo:
        r = self._call(ip, cl=MachineInfo, endpoint="get_machine_info")
        r.available = True
        r.ip = ip
        return r

    def stop_service(self, ip: str, service: str):
        return self._execute_action(ip, service, endpoint="stop_service")

    def restart_service(self, ip: str, service: str):
        return self._execute_action(ip, service, endpoint="restart_service")

    def start_service(self, ip: str, service: str):
        response = self._get(ip, "start_service", service=service)
        if response.status_code == 404:
            raise CoreException(message=f"Agent on {ip} has no start_service endpoint",
                                reason=ERR_REASON_AGENT_ENDPOINT_MISSING)
        return parse_response(response)

    def analyze_syslog(self, ip: str, service: str):
        return self._call(ip, service=service, endpoint='analyze_syslog')

    def probe(self, ip: str) -> dict:
        try:
            body = self._call(ip, endpoint="get_machine_info")
        except BaseException as ex:
            return {"ok": False, "error": str(ex)}
        if not isinstance(body, dict):
            return {"ok": False, "error": "Agent returned an unexpected response"}
        return {"ok": True, "body": body}

    def reboot(self, ip: str):
        try:
            return self._call(ip, endpoint="reboot")
        except BaseException as ex:
            text = str(ex).lower()
            if "connection" in text or "reset" in text or "closed" in text:
                return {"rebooting": True, "note": "The agent closed the connection. The machine may be rebooting."}
            raise

    def _execute_action(self, ip: str, service: str, endpoint):
        return self._call(ip, endpoint, service=service)

    def get_deploy_status(self, ip: str, service: str) -> Deploy:
        r = self._call(ip, endpoint="get_service_info", service=service)
        r = r[service]
        try:
            r["last_start"] = datetime.strptime(r["last_start"][3:], "%Y-%m-%dT%H:%M:%S%z")
        except:
            ...
        return Deploy(port=r["port_from_pid"], port_status=r["port_status"], last_start=r["last_start"])

    def get_port_health(self, ip: str, port: int) -> PortHealth:
        r = self._call(ip, endpoint="get_port_health", port=port, cl=PortHealth)
        _prepare_port_health(r)
        return r

    def _agent_port(self, ip: str) -> int:
        machine = self.machine_repo.get(ip) if ip else None
        port = getattr(machine, "agent_port", None) if machine else None
        if port:
            return int(port)
        return int(self.config.port or 4001)

    def _get(self, ip, endpoint, **kwargs):
        return self._session.get(
            url=f"http://{ip}:{self._agent_port(ip)}/{endpoint}",
            params=kwargs,
            auth=self._credentials(ip),
        )

    def _call(self, ip, endpoint, cl=None, **kwargs):
        return parse_response(self._get(ip, endpoint, **kwargs), cl=cl)
