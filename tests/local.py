"""Keep live tests on this Mac.

The catalog key is the machine IP, and serviceapi probes every machine with health checks on.
Tests that create machines use another address of this Mac with health checks off, and the
session guard fails closed when a machine with health checks on is not local.

Nothing here prints the agent password.
"""

import contextlib
import ipaddress
import os
import re
import subprocess
import time
import uuid
from pathlib import Path

import requests

LOCAL_AGENT_IP = "127.0.0.1"
AGENT_PORT = int(os.environ.get("ALLGREEN_AGENT_PORT", "4001"))
EXAMPLE_SERVICE = "example"
EXAMPLE_UNIT = "allgreen__name_example__env_prod__author_itskovich__version_1.service"
EXAMPLE_URL = "http://127.0.0.1:8090"
TEST_MACHINE_PREFIX = "allgreen-test-"
FIXTURE_IMAGES = ("redis:7-alpine", "monako9255/allgreen-example:latest")

_ROOT = Path(__file__).resolve().parent.parent
_INET = re.compile(r"^\s*inet\s+(\d{1,3}(?:\.\d{1,3}){3})\b", re.MULTILINE)
_IP_ADDR = re.compile(r"\binet\s+(\d{1,3}(?:\.\d{1,3}){3})/\d+")


# ---------------------------------------------------------------- local addresses

def parse_ifconfig(text: str) -> set[str]:
    """IPv4 addresses from `ifconfig -a` (macOS) or `ip -4 -o addr` (Linux) output."""
    found = set(_INET.findall(text or "")) | set(_IP_ADDR.findall(text or ""))
    valid = set()
    for value in found:
        try:
            valid.add(str(ipaddress.IPv4Address(value)))
        except ValueError:
            continue
    return valid


def local_ipv4_addresses() -> set[str]:
    """This Mac's IPv4 addresses. A failed lookup leaves only loopback, so the guard fails closed."""
    addresses = {LOCAL_AGENT_IP}
    for command in (["ifconfig", "-a"], ["ip", "-4", "-o", "addr"]):
        try:
            read = subprocess.run(command, capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            continue
        if read.returncode == 0:
            addresses |= parse_ifconfig(read.stdout)
            break
    return addresses


def is_local_address(value, local: set[str] | None = None) -> bool:
    """Loopback or an address of this machine. Any other value, a hostname included, is remote."""
    text = str(value or "").strip()
    if text.lower() == "localhost":
        return True
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        return False
    if address.is_loopback:
        return True
    return str(address) in (local if local is not None else local_ipv4_addresses())


def free_local_ips(rows, count: int, local: set[str] | None = None) -> list[str]:
    """Non-loopback addresses of this Mac that are not in the catalog yet, for create/delete tests."""
    local = local if local is not None else local_ipv4_addresses()
    taken = {str(row.get("ip") or "").strip() for row in rows or [] if isinstance(row, dict)}
    candidates = []
    for value in sorted(local):
        address = ipaddress.ip_address(value)
        if address.is_loopback or address.is_link_local or value in taken:
            continue
        candidates.append(value)
    return candidates[:count]


# ---------------------------------------------------------------- catalog guard

def checks_enabled(row: dict) -> bool:
    return row.get("healthcheck_enabled") is not False


def remote_checked_machines(rows, local: set[str] | None = None) -> list[str]:
    """IPs of catalog rows that serviceapi would probe and that are not this Mac."""
    local = local if local is not None else local_ipv4_addresses()
    remote = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        if checks_enabled(row) and not is_local_address(row.get("ip"), local):
            remote.append(str(row.get("ip") or ""))
    return remote


def assert_catalog_is_local(rows, local: set[str] | None = None) -> None:
    remote = remote_checked_machines(rows, local)
    if remote:
        raise AssertionError(
            "Health checks are on for machines that are not this Mac: "
            + ", ".join(sorted(remote))
            + ". Turn them off before running live tests."
        )


# ---------------------------------------------------------------- catalog test rows

def machine_body(ip: str, name: str, **extra) -> dict:
    """A catalog row the health loop never probes."""
    body = {
        "ip": ip,
        "name": name,
        "description": "release test machine",
        "env": "test",
        "category": "kg",
        "agent_port": "4001",
        "healthcheck_enabled": False,
    }
    body.update(extra)
    return body


def new_test_machine_name() -> str:
    return f"{TEST_MACHINE_PREFIX}{uuid.uuid4().hex[:4]}"


def is_test_machine(row: dict, local: set[str] | None = None) -> bool:
    return str(row.get("name") or "").startswith(TEST_MACHINE_PREFIX) and is_local_address(row.get("ip"), local)


def delete_test_machine(api, ip: str | None) -> None:
    """Delete a row only if it is a local test machine. A row that is already gone is fine."""
    if not ip:
        return
    rows = api.admin("POST", "/machine/search")
    if not any(row.get("ip") == ip and is_test_machine(row) for row in rows):
        return
    try:
        api.admin("POST", "/machine/delete", json={"ip": ip})
    except AssertionError as error:
        if "not found" not in str(error).lower():
            raise


def leftover_test_machines(rows, local: set[str] | None = None) -> list[str]:
    local = local if local is not None else local_ipv4_addresses()
    return [row["ip"] for row in rows or [] if isinstance(row, dict) and is_test_machine(row, local)]


# ---------------------------------------------------------------- local agent

def agent_credentials() -> tuple[str, str]:
    """Env first, then serviceapi/config.yml agent.*. Never logged."""
    username = os.environ.get("ALLGREEN_AGENT_USER", "").strip()
    password = os.environ.get("ALLGREEN_AGENT_PASSWORD", "")
    if username and password:
        return username, password
    import yaml

    with open(_ROOT / "serviceapi" / "config.yml", encoding="utf-8") as handle:
        config = yaml.safe_load(handle) or {}
    agent = config.get("agent") or {}
    return username or str(agent.get("username") or "agent"), password or str(agent.get("password") or "")


def agent_answers(ip: str = LOCAL_AGENT_IP, port: int = AGENT_PORT, timeout: float = 5) -> bool:
    """Any HTTP reply counts, a 401 included."""
    if not is_local_address(ip):
        raise AssertionError("Tests only talk to the agent on this Mac")
    try:
        requests.get(f"http://{ip}:{port}/", timeout=timeout)
    except requests.RequestException:
        return False
    return True


def agent_get(endpoint: str, timeout: float = 30, **params) -> requests.Response:
    """GET on the local agent with its login. The address is fixed to this Mac."""
    response = requests.get(
        f"http://{LOCAL_AGENT_IP}:{AGENT_PORT}/{endpoint.lstrip('/')}",
        params=params,
        auth=agent_credentials(),
        timeout=timeout,
    )
    return response


# ---------------------------------------------------------------- Docker fixtures

def docker(*args: str, timeout: float = 60, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout, check=check)


def docker_available() -> bool:
    try:
        return docker("info", "--format", "{{.ServerVersion}}", timeout=20, check=False).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def image_present(image: str) -> bool:
    try:
        return docker("image", "inspect", image, timeout=20, check=False).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def first_local_image(images=FIXTURE_IMAGES) -> str | None:
    return next((image for image in images if image_present(image)), None)


def container_running(name: str) -> bool:
    read = docker("ps", "--filter", f"name=^{re.escape(name)}$", "--format", "{{.Names}}", check=False)
    return name in read.stdout.split()


def remove_container(name: str) -> None:
    docker("rm", "-f", name, check=False)


def deploy_unit_name(service: str, env: str = "test", author: str = "test", version: str = "1") -> str:
    return f"allgreen__name_{service}__env_{env}__author_{author}__version_{version}.service"


@contextlib.contextmanager
def fixture_container(name: str, image: str, *command: str):
    """Reuse a running container of this name, or start one and always remove it afterwards.

    A reused container is left running: the parent process owns it.
    """
    if container_running(name):
        yield name
        return
    started = False
    try:
        docker("run", "-d", "--pull", "never", "--label", "allgreen.test=1", "--name", name, image, *command)
        started = True
        yield name
    finally:
        if started or name.startswith("allgreen__name_agtest"):
            remove_container(name)


@contextlib.contextmanager
def throwaway_deploy_container(image: str, env: str = "test"):
    """A uniquely named allgreen__ container, removed in finally even when the test fails."""
    name = deploy_unit_name(f"agtest{uuid.uuid4().hex[:8]}", env=env)
    try:
        docker("run", "-d", "--pull", "never", "--label", "allgreen.test=1", "--name", name, image)
        yield name
    finally:
        remove_container(name)


def wait_until(check, seconds: float = 20, step: float = 1.0):
    deadline = time.monotonic() + seconds
    last = None
    while True:
        last = check()
        if last:
            return last
        if time.monotonic() >= deadline:
            return last
        time.sleep(step)
