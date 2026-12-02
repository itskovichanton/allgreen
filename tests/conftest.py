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
        response = self.http.request(method, f"{SERVICE}{path}", headers=headers, timeout=30, **kwargs)
        data = response.json()
        error = data.get("error") if isinstance(data, dict) else None
        if response.status_code >= 400 or error:
            message = error.get("message") if isinstance(error, dict) else response.reason
            raise AssertionError(message or f"HTTP {response.status_code}")
        return data.get("result", data) if isinstance(data, dict) else data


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
    pin = _pin_from_database(USERNAME)
    response = requests.post(
        f"{SERVICE}/user/auth_with_pin",
        json={"username": USERNAME, "pin": pin},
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
    client = Api(token, session_token)
    yield client
    client.http.close()


@pytest.fixture
def cleanup():
    guard = Cleanup()
    try:
        yield guard
    finally:
        guard.run()


def pytest_configure(config):
    config.addinivalue_line("markers", "unit")
    config.addinivalue_line("markers", "integration")
    config.addinivalue_line("markers", "ui")
