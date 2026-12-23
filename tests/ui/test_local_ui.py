"""Browser walks of Checklists, the environment filter, Links, Health History, Reports, Machines,
and the example service page.

Nothing is sent, restarted, or saved. Browser storage this suite changes is put back, and the
Chrome profile disappears when the browser closes.
"""

import json

import pytest
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC

from tests.conftest import WEB
from tests.local import EXAMPLE_SERVICE, LOCAL_AGENT_IP
from tests.ui.conftest import wait

pytestmark = pytest.mark.ui

ENV_KEY = "allgreen-env-filter"
CHECKLIST_NOTES = {
    "",
    "Loading this day…",
    "Loading…",
    "Moments show up here after a service registers them.",
}


def _body(driver) -> str:
    return driver.find_element(By.TAG_NAME, "body").text


def _stored_envs(driver):
    raw = driver.execute_script(f"return localStorage.getItem('{ENV_KEY}')")
    return json.loads(raw) if raw else None


def _env_button(driver, env: str):
    return driver.find_element(
        By.XPATH, f"//div[@role='group' and @aria-label='Environments']//button[normalize-space()='{env}']",
    )


def test_checklists_board_loads_with_both_views(signed_in):
    driver, client = signed_in
    driver.get(f"{WEB}/checklists")
    wait(driver).until(lambda d: "Checklists" in d.title)
    by_service = wait(driver).until(EC.element_to_be_clickable((By.ID, "checklists-tab-service")))
    timeline = driver.find_element(By.ID, "checklists-tab-timeline")
    assert by_service.text.strip() == "By service"
    assert timeline.text.strip() == "Timeline"
    wait(driver, 30).until(lambda d: d.find_elements(By.CSS_SELECTOR, ".service-list")
                           or "No checklists for this day." in _body(d)
                           or "No services match." in _body(d))
    for note in driver.find_elements(By.CSS_SELECTOR, "#checklists-panel-service .detail .note"):
        assert note.text.strip() in CHECKLIST_NOTES, f"the board shows an error: {note.text}"

    groups = client.service("GET", "/checklistapp/get_items").get("checklists") or []
    example = [
        group for group in groups
        if EXAMPLE_SERVICE in str(group.get("service") or "").lower()
        or f"__name_{EXAMPLE_SERVICE}__" in str(group.get("service_name") or "")
    ]
    if example:
        names = [item.text.lower() for item in driver.find_elements(By.CSS_SELECTOR, ".service-list .service-name")]
        assert any(EXAMPLE_SERVICE in name for name in names), "the example checklist card is missing"

    timeline.click()
    wait(driver).until(lambda d: d.find_element(By.ID, "checklists-tab-timeline").get_attribute("aria-selected") == "true")
    wait(driver).until(EC.presence_of_element_located((By.ID, "checklists-panel-timeline")))
    driver.find_element(By.ID, "checklists-tab-service").click()
    wait(driver).until(EC.presence_of_element_located((By.ID, "checklists-panel-service")))


@pytest.mark.parametrize("path", ["/", "/checklists"], ids=["health", "checklists"])
def test_env_filter_falls_back_to_prod_and_keeps_the_last_env_on(signed_in, path):
    driver, _client = signed_in
    driver.get(f"{WEB}{path}")
    wait(driver).until(EC.presence_of_element_located((By.CSS_SELECTOR, "div[aria-label='Environments']")))
    previous = driver.execute_script(f"return localStorage.getItem('{ENV_KEY}')")
    try:
        driver.execute_script(f"localStorage.setItem('{ENV_KEY}', '[]')")
        driver.refresh()
        prod = wait(driver).until(lambda d: _env_button(d, "prod"))
        assert prod.get_attribute("aria-pressed") == "true", "an empty stored list must behave as prod"
        stored = _stored_envs(driver)
        assert isinstance(stored, list) and stored, "the filter must persist a non-empty list after load"
        assert stored == ["prod"]

        prod.click()
        assert _env_button(driver, "prod").get_attribute("aria-pressed") == "true", "the last env cannot be turned off"
        assert _stored_envs(driver) == ["prod"]
    finally:
        if previous is None:
            driver.execute_script(f"localStorage.removeItem('{ENV_KEY}')")
        else:
            driver.execute_script(f"localStorage.setItem('{ENV_KEY}', arguments[0])", previous)


def test_links_page_loads(signed_in):
    driver, _client = signed_in
    driver.get(f"{WEB}/links")
    wait(driver).until(lambda d: "Links" in d.title)
    wait(driver).until(EC.presence_of_element_located((By.XPATH, "//h2[contains(@class,'section') and normalize-space()='Services']")))
    assert driver.find_elements(By.CSS_SELECTOR, ".workspace")
    assert driver.find_element(By.XPATH, "//button[normalize-space()='Settings']")


def test_health_history_view_from_the_query_and_from_the_tab(signed_in):
    driver, _client = signed_in
    driver.get(f"{WEB}/?view=history")
    history_tab = wait(driver).until(EC.presence_of_element_located((By.ID, "health-view-history")))
    wait(driver).until(lambda d: d.find_element(By.ID, "health-view-history").get_attribute("aria-selected") == "true")
    assert history_tab.text.strip() == "History"
    wait(driver, 30).until(lambda d: d.find_elements(By.CSS_SELECTOR, ".health-history")
                           or "No health checks yet." in _body(d))
    if driver.find_elements(By.CSS_SELECTOR, ".service-list .service"):
        assert driver.find_elements(By.CSS_SELECTOR, ".health-history")

    driver.find_element(By.ID, "health-view-problems").click()
    wait(driver).until(lambda d: "view=history" not in d.current_url)
    driver.find_element(By.ID, "health-view-history").click()
    wait(driver).until(lambda d: "view=history" in d.current_url)
    driver.find_element(By.ID, "health-view-problems").click()
    wait(driver).until(lambda d: d.find_element(By.ID, "health-view-problems").get_attribute("aria-selected") == "true")


def test_settings_reports_tab_shows_the_stored_choices(signed_in):
    driver, client = signed_in
    stored = client.admin("GET", "/settings/reports")
    driver.get(f"{WEB}/settings?tab=reports")
    wait(driver).until(EC.presence_of_element_located((By.XPATH, "//h2[normalize-space()='Daily report']")))
    wait(driver).until(lambda d: "Loading report settings" not in _body(d))
    labels = {
        "Format": {"pdf": "PDF", "html": "HTML"},
        "Sections": {
            "checklists": "Checklists",
            "checklist_problems": "Checklist problems",
            "by_service": "By service",
            "health": "Health and actions",
        },
    }
    chosen = {"Format": stored["formats"], "Sections": stored["sections"]}

    def mismatches(d):
        wrong = []
        for legend, items in labels.items():
            for key, label in items.items():
                box = d.find_element(
                    By.XPATH,
                    f"//fieldset[legend[normalize-space()='{legend}']]//label[span[normalize-space()='{label}']]/input",
                )
                if box.is_selected() != (key in chosen[legend]):
                    wrong.append(f"{legend} {label}")
        return wrong

    try:
        wait(driver).until(lambda d: not mismatches(d))
    except TimeoutException:
        pass
    assert mismatches(driver) == [], "the Reports tab does not show the stored formats and sections"
    send = driver.find_element(By.XPATH, "//button[normalize-space()='Send now']")
    assert send.is_displayed()
    assert client.admin("GET", "/settings/reports")["last_sent_at"] == stored["last_sent_at"]


def test_machines_page_shows_the_local_agent(signed_in):
    driver, _client = signed_in
    driver.get(f"{WEB}/machines")
    wait(driver).until(lambda d: "local-agent" in _body(d) or LOCAL_AGENT_IP in _body(d))


def test_example_service_page_loads(signed_in):
    driver, _client = signed_in
    driver.get(f"{WEB}/service-info/{EXAMPLE_SERVICE}")
    wait(driver).until(lambda d: "Files" in _body(d) and "Team" in _body(d))
    assert "Runtime" in _body(driver)
    assert not driver.find_elements(By.CSS_SELECTOR, "p.state"), "the service page shows a load error"


def test_restart_dialog_cancel_does_not_restart(signed_in):
    driver, client = signed_in
    driver.get(f"{WEB}/service-info/{EXAMPLE_SERVICE}")
    wait(driver).until(lambda d: "Files" in _body(d) and "Team" in _body(d))
    buttons = driver.find_elements(By.CSS_SELECTOR, "button.action-btn--restart")
    if not buttons:
        pytest.skip("This account has no service actions")
    before = client.service("POST", "/deploy/list", json={
        "filter": {"machine": {"ip": LOCAL_AGENT_IP}},
        "with_machines": False,
        "with_healthcheck": False,
    })["deploys"]
    started = {d.get("systemd_name"): d.get("last_start") for d in before}

    buttons[0].click()
    dialog = wait(driver).until(EC.visibility_of_element_located((
        By.XPATH, "//div[contains(@class,'modal') and @role='dialog'][.//h2[normalize-space()='Restart this service?']]",
    )))
    cancel = dialog.find_element(By.XPATH, ".//div[contains(@class,'modal-actions')]//button[normalize-space()='Cancel']")
    assert cancel.is_enabled()
    cancel.click()
    wait(driver).until(lambda d: not d.find_elements(By.XPATH, "//h2[normalize-space()='Restart this service?']"))
    assert not driver.find_elements(By.CSS_SELECTOR, "button.action-btn--restart .spinner")

    after = client.service("POST", "/deploy/list", json={
        "filter": {"machine": {"ip": LOCAL_AGENT_IP}},
        "with_machines": False,
        "with_healthcheck": False,
    })["deploys"]
    for deploy in after:
        name = deploy.get("systemd_name")
        if name in started and started[name]:
            assert deploy.get("last_start") == started[name], f"{name} was restarted"
