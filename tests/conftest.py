"""Shared fixtures. Nothing here prints a PIN or a token."""

import base64
import json
import os
import subprocess

import pytest
import requests

SERVICE = os.environ.get("ALLGREEN_SERVICE_URL", "http://127.0.0.1:8081")
ADMIN = os.environ.get("ALLGREEN_ADMIN_URL", "http://127.0.0.1:8082")
WEB = os.environ.get("ALLGREEN_WEB_URL", "http://127.0.0.1:3000")
USERNAME = os.environ.get("ALLGREEN_TEST_USER", "admin")


def _pin_from_database(username: str) -> str:
    explicit = os.environ.get("ALLGREEN_TEST_PIN", "").strip()
    if explicit:
        return explicit
    sql = (
        "SELECT q.pin FROM quick_access q "
        "JOIN \"user\" u ON u.id = q.user_id "
        f"WHERE u.username = '{username}' LIMIT 1"
    )
    listed = subprocess.run(
        ["docker", "ps", "--format", "{{.Names}}"],
        check=True,
        capture_output=True,
        text=True,
    )
    names = [
        line.strip() for line in listed.stdout.splitlines()
        if "postgres" in line and "glitchtip" not in line
    ]
    if not names:
        raise RuntimeError("postgres container is not running")
    read = subprocess.run(
        ["docker", "exec", names[0], "psql", "-U", "allgreen", "-d", "allgreen_admin", "-tAc", sql],
        check=True,
        capture_output=True,
        text=True,
    )
    pin = read.stdout.strip()
    if not pin:
        raise RuntimeError("admin PIN is not in quick_access")
    return pin


def _claims(token: str) -> dict:
    part = token.split(".")[1]
    part += "=" * (-len(part) % 4)
    return json.loads(base64.urlsafe_b64decode(part))


def _postgres_container() -> str:
    listed = subprocess.run(
        ["docker", "ps", "--format", "{{.Names}}"],
        check=True,
        capture_output=True,
        text=True,
    )
    names = [
        line.strip() for line in listed.stdout.splitlines()
        if "postgres" in line and "glitchtip" not in line
    ]
    if not names:
        raise RuntimeError("postgres container is not running")
    return names[0]


def psql(sql: str) -> str:
    """Run one statement on the admin database. Callers must not log the SQL when it contains a PIN."""
    read = subprocess.run(
        ["docker", "exec", _postgres_container(), "psql", "-U", "allgreen", "-d", "allgreen_admin",
         "-v", "ON_ERROR_STOP=1", "-tAc", sql],
        check=True,
        capture_output=True,
        text=True,
    )
    return read.stdout.strip()


def grant_console_login(user_id: int, pin: str) -> None:
    """A created user has no PIN. Sign-in also requires the console permission, which the user form does not store."""
    if not pin.isdigit() or len(pin) != 6:
        raise RuntimeError("PIN must be 6 digits")
    uid = int(user_id)
    psql(f"DELETE FROM quick_access WHERE user_id = {uid}")
    psql(f"INSERT INTO quick_access (pin, updated_at, user_id) VALUES ('{pin}', now(), {uid})")
    psql(
        "INSERT INTO user_permission (user_id, permission_id) "
        f"SELECT {uid}, id FROM dict_user_permission WHERE name = 'service_adminui' "
        "AND NOT EXISTS (SELECT 1 FROM user_permission up "
        "JOIN dict_user_permission d ON d.id = up.permission_id "
        f"WHERE up.user_id = {uid} AND d.name = 'service_adminui')"
    )


def open_session(username: str, pin: str) -> "Api":
    response = requests.post(
        f"{SERVICE}/user/auth_with_pin",
        json={"username": username, "pin": pin},
        timeout=20,
    )
    body = response.json()
    if response.status_code >= 400 or body.get("error"):
        raise RuntimeError("sign-in failed")
    token = body.get("result")
    if isinstance(token, dict):
        token = token.get("jwtToken") or token.get("token") or ""
    if not isinstance(token, str) or token.count(".") != 2:
        raise RuntimeError("sign-in did not return a token")
    session_token = _claims(token).get("sessionToken") or ""
    if not session_token:
        raise RuntimeError("token has no session")
    return Api(token, session_token)


class Api:
    def __init__(self, jwt: str, session_token: str):
        self.jwt = jwt
        self.session_token = session_token
        self.http = requests.Session()

    def admin(self, method: str, path: str, **kwargs):
        headers = dict(kwargs.pop("headers", {}))
        headers["sessionToken"] = self.session_token
        response = self.http.request(method, f"{ADMIN}{path}", headers=headers, timeout=30, **kwargs)
        data = response.json()
        error = data.get("error") if isinstance(data, dict) else None
        if response.status_code >= 400 or error:
            message = error.get("message") if isinstance(error, dict) else response.reason
            raise AssertionError(message or f"HTTP {response.status_code}")
        return data.get("result", data) if isinstance(data, dict) else data

    def service(self, method: str, path: str, **kwargs):
        headers = dict(kwargs.pop("headers", {}))
        headers["Authorization"] = f"Bearer {self.jwt}"
        timeout = kwargs.pop("timeout", 60 if path.startswith("/checklistapp/") else 30)
        response = self.http.request(method, f"{SERVICE}{path}", headers=headers, timeout=timeout, **kwargs)
        data = response.json()
        error = data.get("error") if isinstance(data, dict) else None
        if response.status_code >= 400 or error:
            message = error.get("message") if isinstance(error, dict) else response.reason
            raise AssertionError(message or f"HTTP {response.status_code}")
        return data.get("result", data) if isinstance(data, dict) else data

    def adopt(self, other: "Api") -> None:
        """Point this client at a newly opened session. A later sign-in replaces the previous one in memory."""
        self.jwt = other.jwt
        self.session_token = other.session_token


class Cleanup:
    def __init__(self):
        self._steps: list = []

    def add(self, step):
        self._steps.append(step)

    def run(self):
        errors = []
        while self._steps:
            step = self._steps.pop()
            try:
                step()
            except Exception as error:  # a failed restore must still try the rest
                errors.append(error)
        if errors:
            raise errors[0]


@pytest.fixture(scope="session")
def api():
    client = open_session(USERNAME, _pin_from_database(USERNAME))
    yield client
    client.http.close()


@pytest.fixture
def cleanup():
    guard = Cleanup()
    try:
        yield guard
    finally:
        guard.run()


@pytest.fixture(scope="session")
def local_only(api):
    """Live suites run only against this Mac: the local agent answers, and no remote machine is probed."""
    from tests.local import (
        AGENT_PORT, LOCAL_AGENT_IP, agent_answers, assert_catalog_is_local, leftover_test_machines,
    )

    assert agent_answers(), f"The local agent does not answer on {LOCAL_AGENT_IP}:{AGENT_PORT}"
    assert_catalog_is_local(api.admin("POST", "/machine/search"))
    yield
    api.adopt(open_session(USERNAME, _pin_from_database(USERNAME)))
    rows = api.admin("POST", "/machine/search")
    leftovers = leftover_test_machines(rows)
    for ip in leftovers:
        api.admin("POST", "/machine/delete", json={"ip": ip})
    assert_catalog_is_local(api.admin("POST", "/machine/search"))
    assert not leftovers, f"Tests left machines in the catalog: {', '.join(leftovers)}"


@pytest.fixture(autouse=True)
def _live_suites_stay_local(request):
    if request.node.get_closest_marker("integration") or request.node.get_closest_marker("ui"):
        request.getfixturevalue("local_only")


def pytest_configure(config):
    config.addinivalue_line("markers", "unit")
    config.addinivalue_line("markers", "integration")
    config.addinivalue_line("markers", "ui")
