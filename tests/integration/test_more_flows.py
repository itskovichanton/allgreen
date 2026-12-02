"""Further release flows: a reader account, a machine address change, mail, and service files.

Each test puts the catalog back. Mail and Telegram are only read. Nothing here prints a PIN,
a token, or SMTP settings.
"""

import uuid

import pytest
import requests

from tests.conftest import USERNAME, _pin_from_database, grant_console_login, open_session, psql

pytestmark = pytest.mark.integration

EXAMPLE = "http://127.0.0.1:8090"


def _reader(api):
    suffix = uuid.uuid4().hex[:8]
    username = f"agtest{suffix}"
    pin = f"{uuid.uuid4().int % 1_000_000:06d}"
    created = api.admin("POST", "/user/create", json={
        "username": username,
        "name": "Release reader",
        "email": f"{username}@example.com",
        "telegram_username": username,
        "role": "user",
        "permissions": ["read_health", "user_read"],
    })
    grant_console_login(created["id"], pin)
    return created, username, pin


def _drop_reader(api, user_id):
    psql(f"DELETE FROM quick_access WHERE user_id = {int(user_id)}")
    try:
        api.admin("POST", "/user/delete", json={"id": user_id})
    except AssertionError as error:
        if "exist" not in str(error).lower() and "существ" not in str(error).lower():
            raise


def test_reader_cannot_change_machines_or_health_limits(api):
    created, username, pin = _reader(api)
    previous = api.admin("GET", "/settings/service/example")
    reader = open_session(username, pin)
    try:
        me = reader.admin("GET", "/user/me")
        assert me.get("username") == username
        assert "user_cu" not in (me.get("permissions") or [])
        with pytest.raises(AssertionError, match="permission"):
            reader.admin("POST", "/machine/save", json={
                "ip": "10.255.250.250",
                "name": "allgreen-test-denied",
                "description": "",
                "env": "test",
                "category": "kg",
                "agent_port": "4001",
            })
        with pytest.raises(AssertionError, match="permission"):
            reader.admin("POST", "/settings/service/example", json={
                "server_response_max_time_sec": 30,
            })
    finally:
        api.adopt(open_session(USERNAME, _pin_from_database(USERNAME)))
        if isinstance(previous, dict):
            api.admin("POST", "/settings/service/example", json={"reset": True})
            if previous.get("overrides"):
                body = {key: previous["limits"][key] for key in previous["overrides"]}
                api.admin("POST", "/settings/service/example", json=body)
        rows = api.admin("POST", "/machine/search")
        for row in rows:
            if row.get("ip") == "10.255.250.250" and str(row.get("name", "")).startswith("allgreen-test-"):
                api.admin("POST", "/machine/delete", json={"ip": row["ip"]})
        _drop_reader(api, created["id"])


def test_machine_address_change_is_reverted(api, cleanup):
    suffix = uuid.uuid4().hex[:4]
    ip = f"10.255.{int(suffix[:2], 16) % 200 + 1}.{int(suffix[2:], 16) % 200 + 1}"
    moved = f"10.254.{int(suffix[:2], 16) % 200 + 1}.{int(suffix[2:], 16) % 200 + 1}"
    name = f"allgreen-test-{suffix}"
    current = {"ip": None}

    def remove():
        if not current["ip"]:
            return
        rows = api.admin("POST", "/machine/search")
        if any(row["ip"] == current["ip"] and str(row.get("name", "")).startswith("allgreen-test-") for row in rows):
            api.admin("POST", "/machine/delete", json={"ip": current["ip"]})

    cleanup.add(remove)
    saved = api.admin("POST", "/machine/save", json={
        "ip": ip,
        "name": name,
        "description": "release test machine",
        "env": "test",
        "category": "kg",
        "agent_port": "4001",
    })
    current["ip"] = saved["ip"]
    moved_row = api.admin("POST", "/machine/save", json={
        "original_ip": ip,
        "ip": moved,
        "name": name,
        "description": "release test machine",
        "env": "test",
        "category": "kg",
        "agent_port": "4001",
    })
    current["ip"] = moved_row["ip"]
    rows = api.admin("POST", "/machine/search")
    assert all(row["ip"] != ip for row in rows)
    assert any(row["ip"] == moved and row["name"] == name for row in rows)
    remove()
    current["ip"] = None
    rows = api.admin("POST", "/machine/search")
    assert all(row["ip"] not in {ip, moved} for row in rows)


def test_mail_and_telegram_are_readable_and_an_empty_recipient_is_rejected(api):
    before = api.admin("GET", "/settings/mail")
    telegram = api.admin("GET", "/settings/telegram")
    assert isinstance(before.get("password_set"), bool)
    assert "password" not in before
    assert isinstance(telegram.get("token_set"), bool)
    assert "token" not in telegram
    with pytest.raises(AssertionError) as caught:
        api.admin("POST", "/settings/mail/test", json={"to": ""})
    message = str(caught.value)
    assert "Recipient is required" in message or "SMTP host" in message
    assert api.admin("GET", "/settings/mail") == before
    assert api.admin("GET", "/settings/telegram") == telegram


def test_example_materials_and_admin_file_list(api):
    listed = api.admin("GET", "/service/files", params={"service": "example"})
    assert isinstance(listed, list)
    try:
        direct = requests.get(f"{EXAMPLE}/paas/files", timeout=8)
    except requests.RequestException:
        direct = None
    if direct is not None and direct.ok:
        text = direct.text
        assert "overview.txt" in text or "counter.txt" in text
    names = [row.get("name") for row in listed if isinstance(row, dict)]
    download_name = next((name for name in names if name), None)
    if not download_name:
        return
    response = api.http.get(
        "http://127.0.0.1:8082/service/files/download",
        headers={"sessionToken": api.session_token},
        params={"service": "example", "name": download_name},
        timeout=30,
    )
    assert response.status_code == 200
    assert response.content
