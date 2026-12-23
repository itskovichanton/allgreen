"""Live flows against the local agent and the example container on this Mac.

Every setting that is saved is the value that was read, and the cleanup writes the
original back. No report, mail, or Telegram message is sent. Nothing here prints the
agent password.
"""

import datetime

import pytest

from tests.local import (
    EXAMPLE_SERVICE,
    EXAMPLE_UNIT,
    LOCAL_AGENT_IP,
    agent_get,
    assert_catalog_is_local,
    docker_available,
    first_local_image,
    throwaway_deploy_container,
    wait_until,
)

pytestmark = pytest.mark.integration

REMOTE_SAMPLE = "203.0.113.7"
REPORT_KEYS = ("send_time_utc", "recipient_ids", "enabled", "formats", "sections")


def _today() -> str:
    return datetime.datetime.now(datetime.timezone.utc).date().isoformat()


def _local_agent_row(api) -> dict:
    rows = api.admin("POST", "/machine/search")
    row = next((row for row in rows if row.get("ip") == LOCAL_AGENT_IP), None)
    assert row is not None, f"{LOCAL_AGENT_IP} is not in the catalog"
    return row


def test_machine_search_has_the_local_agent_with_health_checks_on(api):
    row = _local_agent_row(api)
    assert row["healthcheck_enabled"] is True
    assert int(row["agent_port"]) == 4001


def test_local_agent_status_is_reachable(api):
    rows = api.service("GET", "/machine/status", params={"ip": LOCAL_AGENT_IP})
    assert isinstance(rows, list) and len(rows) == 1
    status = rows[0]
    assert status["ip"] == LOCAL_AGENT_IP
    assert status["healthcheck_enabled"] is True
    assert status["reachable"] is True, status.get("connection_error") or "agent is unreachable"
    assert not status.get("connection_error")


def test_deploy_list_from_the_local_agent_has_the_example_service(api):
    listing = api.service("POST", "/deploy/list", json={
        "filter": {"machine": {"ip": LOCAL_AGENT_IP}},
        "with_machines": False,
        "with_healthcheck": False,
        "with_syslog_problems": False,
    })
    deploys = listing["deploys"]
    assert isinstance(deploys, list)
    assert all(deploy.get("machine") == LOCAL_AGENT_IP for deploy in deploys)
    example = next((deploy for deploy in deploys if deploy.get("systemd_name") == EXAMPLE_UNIT), None)
    assert example is not None, "the example container is not reported by the local agent"
    assert example["name"] == EXAMPLE_SERVICE
    assert example["env"] == "prod"
    assert not example.get("connection_error")


def test_checklist_items_and_checklists_are_lists(api):
    payload = api.service("GET", "/checklistapp/get_items")
    assert isinstance(payload["items"], list)
    assert isinstance(payload["checklists"], list)
    assert "prod" in payload["envs"]
    assert isinstance(payload["now"], str) and payload["now"].endswith("Z")
    for group in payload["checklists"]:
        assert isinstance(group, dict)


def test_checklist_history_for_today(api):
    history = api.service("GET", "/checklistapp/history", params={"day": _today()})
    assert isinstance(history, list)
    for group in history:
        assert isinstance(group, dict)


def test_checklist_history_rejects_a_bad_day(api):
    with pytest.raises(AssertionError, match="YYYY-MM-DD"):
        api.service("GET", "/checklistapp/history", params={"day": "yesterday"})


@pytest.mark.parametrize("params", [
    {"service": EXAMPLE_SERVICE},
    {"kind": "machines"},
], ids=["example", "machines"])
def test_service_history_for_today(api, params):
    day = _today()
    payload = api.service("GET", "/checklistapp/service-history", params={"day": day, "tz": "UTC", **params})
    assert isinstance(payload, dict)
    assert payload["day"] == day
    assert payload["tz"] == "UTC"
    assert isinstance(payload["actions"], list)


def test_service_history_needs_a_timezone(api):
    with pytest.raises(AssertionError, match="Timezone"):
        api.service("GET", "/checklistapp/service-history",
                    params={"service": EXAMPLE_SERVICE, "day": _today(), "tz": "Nowhere/City"})


def test_links_graph(api):
    graph = api.service("GET", "/links")
    assert isinstance(graph["nodes"], list)
    assert isinstance(graph.get("edges", []), list)
    assert all(isinstance(node.get("id"), str) and node["id"] for node in graph["nodes"])


def test_example_links_round_trip(api, cleanup):
    original = api.admin("GET", "/service/links", params={"service": EXAMPLE_SERVICE})
    assert isinstance(original, list)
    cleanup.add(lambda: api.admin("PUT", "/service/links", json={"name": EXAMPLE_SERVICE, "links": original}))

    saved = api.admin("PUT", "/service/links", json={"name": EXAMPLE_SERVICE, "links": original})
    assert saved == original
    assert api.admin("GET", "/service/links", params={"service": EXAMPLE_SERVICE}) == original


def test_example_links_reject_a_bad_url_and_keep_the_list(api):
    before = api.admin("GET", "/service/links", params={"service": EXAMPLE_SERVICE})
    with pytest.raises(AssertionError, match="http"):
        api.admin("PUT", "/service/links", json={
            "name": EXAMPLE_SERVICE,
            "links": [{"title": "Bad", "url": "ftp://localhost/file"}],
        })
    assert api.admin("GET", "/service/links", params={"service": EXAMPLE_SERVICE}) == before


def test_report_settings_round_trip_without_sending(api, cleanup):
    original = api.admin("GET", "/settings/reports")
    body = {key: original[key] for key in REPORT_KEYS}
    cleanup.add(lambda: api.admin("POST", "/settings/reports", json=body))

    saved = api.admin("POST", "/settings/reports", json=body)
    assert {key: saved[key] for key in REPORT_KEYS} == body
    assert saved["last_sent_at"] == original["last_sent_at"], "saving must not send a report"
    again = api.admin("GET", "/settings/reports")
    assert {key: again[key] for key in REPORT_KEYS} == body


def test_report_settings_reject_an_empty_format_list_and_keep_the_stored_one(api):
    before = api.admin("GET", "/settings/reports")
    body = {key: before[key] for key in REPORT_KEYS}
    body["formats"] = []
    with pytest.raises(AssertionError, match="format"):
        api.admin("POST", "/settings/reports", json=body)
    assert api.admin("GET", "/settings/reports")["formats"] == before["formats"]


def test_healthcheck_settings_are_readable(api):
    settings = api.service("GET", "/healthcheck/settings")
    assert isinstance(settings, dict) and settings


def test_healthcheck_run_for_example_checks_the_local_deploy(api):
    # Only deploys on machines with health checks on are checked, and the session guard keeps those local.
    assert_catalog_is_local(api.admin("POST", "/machine/search"))
    result = api.service("POST", f"/healthcheck/run/{EXAMPLE_SERVICE}")
    assert result["accepted"] is True
    assert result["service"] == EXAMPLE_SERVICE
    if result.get("running"):
        pytest.skip("Another check of example was already running")
    assert result["checked"] >= 1


def test_local_only_guard_rejects_a_remote_machine_with_health_checks_on(api):
    rows = api.admin("POST", "/machine/search")
    assert_catalog_is_local(rows)
    with pytest.raises(AssertionError, match=REMOTE_SAMPLE):
        assert_catalog_is_local(rows + [{"ip": REMOTE_SAMPLE, "healthcheck_enabled": True}])
    assert_catalog_is_local(rows + [{"ip": REMOTE_SAMPLE, "healthcheck_enabled": False}])


def test_local_agent_finds_a_throwaway_container():
    if not docker_available():
        pytest.skip("Docker is not available")
    image = first_local_image()
    if not image:
        pytest.skip("No fixture image is present locally")
    with throwaway_deploy_container(image) as name:
        def listed():
            response = agent_get("find_services", timeout=20)
            assert response.status_code == 200, f"find_services answered HTTP {response.status_code}"
            return name in response.text

        assert wait_until(listed, seconds=20, step=2), "the local agent did not report the new container"
