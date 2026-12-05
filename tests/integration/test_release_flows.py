"""Live flows. Every test puts back the rows and settings it touched."""

import uuid

import pytest
import requests

from tests.conftest import SERVICE, USERNAME

pytestmark = pytest.mark.integration


def test_wrong_pin_is_rejected_and_the_real_one_opens_a_session(api):
    denied = requests.post(
        f"{SERVICE}/user/auth_with_pin",
        json={"username": USERNAME, "pin": "000000"},
        timeout=20,
    )
    assert denied.status_code == 403
    me = api.admin("GET", "/user/me")
    assert me["username"] == USERNAME


def test_health_checks_are_readable(api):
    payload = api.service("GET", "/checklistapp/get_items")
    assert isinstance(payload["items"], list)
    assert isinstance(payload["checklists"], list)


def test_global_health_limits_round_trip(api, cleanup):
    original = api.admin("GET", "/settings/service")
    cleanup.add(lambda: api.admin("POST", "/settings/service", json=original))

    refresh = int(original["page_refresh_sec"])
    changed = dict(original)
    changed["page_refresh_sec"] = 12 if refresh != 12 else 13
    saved = api.admin("POST", "/settings/service", json=changed)
    assert saved["page_refresh_sec"] == changed["page_refresh_sec"]
    assert "db_response_max_time_sec" not in saved
    again = api.admin("GET", "/settings/service")
    assert again["page_refresh_sec"] == changed["page_refresh_sec"]


def test_service_limit_override_round_trip(api, cleanup):
    original = api.admin("GET", "/settings/service/example")

    def restore():
        api.admin("POST", "/settings/service/example", json={"reset": True})
        if original.get("overrides"):
            body = {key: original["limits"][key] for key in original["overrides"]}
            api.admin("POST", "/settings/service/example", json=body)

    cleanup.add(restore)
    saved = api.admin("POST", "/settings/service/example", json={
        "server_response_max_time_sec": 30,
        "external_urls_response_max_time_sec": original["limits"]["external_urls_response_max_time_sec"],
        "port_max_latency_seconds": original["limits"]["port_max_latency_seconds"],
    })
    assert saved["limits"]["server_response_max_time_sec"] == 30
    assert "server_response_max_time_sec" in saved["overrides"]


def test_admin_account_cannot_be_deleted(api):
    me = api.admin("GET", "/user/me")
    with pytest.raises(AssertionError):
        api.admin("POST", "/user/delete", json={"id": me["id"]})
    still = api.admin("GET", "/user/me")
    assert still["username"] == USERNAME


def test_create_and_delete_a_user(api, cleanup):
    suffix = uuid.uuid4().hex[:8]
    username = f"agtest{suffix}"
    created = {}

    def remove():
        if created.get("id"):
            api.admin("POST", "/user/delete", json={"id": created["id"]})

    cleanup.add(remove)
    created.update(api.admin("POST", "/user/create", json={
        "username": username,
        "name": "Release test",
        "email": f"{username}@example.com",
        "telegram_username": username,
        "role": "user",
        "permissions": [],
    }))
    found = api.admin("POST", "/user/search")
    assert any(row["username"] == username for row in found)
    remove()
    created.clear()
    found = api.admin("POST", "/user/search")
    assert all(row["username"] != username for row in found)


def test_create_and_delete_a_machine(api, cleanup):
    suffix = uuid.uuid4().hex[:4]
    ip = f"10.255.{int(suffix[:2], 16) % 200 + 1}.{int(suffix[2:], 16) % 200 + 1}"
    name = f"allgreen-test-{suffix}"
    created = {"ip": None}

    def remove():
        if not created["ip"]:
            return
        rows = api.admin("POST", "/machine/search")
        if any(row["ip"] == created["ip"] and str(row.get("name", "")).startswith("allgreen-test-") for row in rows):
            api.admin("POST", "/machine/delete", json={"ip": created["ip"]})

    cleanup.add(remove)
    saved = api.admin("POST", "/machine/save", json={
        "ip": ip,
        "name": name,
        "description": "release test machine",
        "env": "test",
        "category": "kg",
        "agent_port": "4001",
    })
    created["ip"] = saved["ip"]
    rows = api.admin("POST", "/machine/search")
    assert any(row["ip"] == ip and row["name"] == name for row in rows)
    remove()
    created["ip"] = None
    rows = api.admin("POST", "/machine/search")
    assert all(row["ip"] != ip for row in rows)
