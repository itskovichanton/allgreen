"""Browser walk of sign-in, health limits, machines, and users.

The same steps run in Chrome. Each scenario restores what it changed through the API
as well as through the screen, so a failed click still leaves the catalog as it was.
"""

import uuid

import pytest
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC

from tests.conftest import WEB
from tests.local import delete_test_machine, free_local_ips, new_test_machine_name
from tests.ui.conftest import click_when_stable, wait as _wait

pytestmark = pytest.mark.ui


def test_health_limit_dialog_saves_and_returns_to_defaults(signed_in, cleanup):
    driver, api = signed_in
    original = api.admin("GET", "/settings/service/example")

    def restore():
        api.admin("POST", "/settings/service/example", json={"reset": True})
        if original.get("overrides"):
            body = {key: original["limits"][key] for key in original["overrides"]}
            api.admin("POST", "/settings/service/example", json=body)

    cleanup.add(restore)
    driver.get(f"{WEB}/")
    click_when_stable(driver, (
        By.XPATH, "//h3[contains(@class,'item-title') and contains(., 'EXAMPLE')]",
    ))
    _wait(driver).until(EC.visibility_of_element_located((By.CSS_SELECTOR, ".limits-modal")))
    field = _wait(driver).until(EC.element_to_be_clickable((
        By.CSS_SELECTOR, ".limits-modal input[type='number']",
    )))
    driver.execute_script(
        """
        const el = arguments[0];
        el.focus();
        el.value = '30';
        el.dispatchEvent(new Event('input', {bubbles: true}));
        el.dispatchEvent(new Event('change', {bubbles: true}));
        """,
        field,
    )
    driver.find_element(By.CSS_SELECTOR, ".limits-btn--save").click()
    _wait(driver).until(lambda d: "Saved" in d.find_element(By.CSS_SELECTOR, ".limits-modal").text)
    saved = api.admin("GET", "/settings/service/example")
    assert saved["limits"]["server_response_max_time_sec"] == 30
    driver.find_element(By.XPATH, "//button[contains(., 'Use defaults')]").click()
    _wait(driver).until(lambda d: "defaults" in d.find_element(By.CSS_SELECTOR, ".limits-modal").text.lower())


def test_machines_page_shows_the_catalog(signed_in):
    driver, _api = signed_in
    driver.get(f"{WEB}/machines")
    _wait(driver).until(lambda d: "Machines" in d.find_element(By.TAG_NAME, "body").text
                        and "Loading machines" not in d.find_element(By.TAG_NAME, "body").text)
    body = driver.find_element(By.TAG_NAME, "body").text
    assert "Machines" in body


def test_settings_can_add_and_remove_a_machine(signed_in, cleanup):
    driver, api = signed_in
    free = free_local_ips(api.admin("POST", "/machine/search"), 1)
    if not free:
        pytest.skip("Every address of this Mac is already in the catalog")
    ip = free[0]
    name = new_test_machine_name()
    cleanup.add(lambda: delete_test_machine(api, ip))
    driver.get(f"{WEB}/settings?tab=machines")
    _wait(driver).until(EC.element_to_be_clickable((By.XPATH, "//button[contains(., 'New machine')]"))).click()
    labels = {
        "IP": ip,
        "Name": name,
        "Description": "release test machine",
        "Environment": "test",
        "Category": "kg",
    }
    for label, value in labels.items():
        field = driver.find_element(By.XPATH, f"//label[starts-with(normalize-space(.), '{label}')]/input")
        field.clear()
        field.send_keys(value)
    checks = driver.find_element(
        By.XPATH, "//form[contains(@class,'settings-form')]//label[contains(., 'Health checks')]/input[@type='checkbox']",
    )
    if checks.is_selected():
        checks.click()
    assert not checks.is_selected(), "a test machine must be saved with health checks off"
    driver.find_element(By.XPATH, "//form[contains(@class,'settings-form')]//button[@type='submit']").click()
    _wait(driver).until(lambda d: name in d.find_element(By.TAG_NAME, "body").text)
    saved = next(row for row in api.admin("POST", "/machine/search") if row["ip"] == ip)
    assert saved["healthcheck_enabled"] is False
    row = driver.find_element(By.XPATH, f"//button[contains(@class,'machine-row') and contains(., '{name}')]")
    row.click()
    _wait(driver).until(EC.element_to_be_clickable((By.XPATH, "//button[contains(., 'Delete')]"))).click()
    _wait(driver).until(lambda d: name not in d.find_element(By.TAG_NAME, "body").text)
    assert all(row["ip"] != ip for row in api.admin("POST", "/machine/search"))


def test_settings_can_add_and_remove_a_user(signed_in, cleanup):
    driver, api = signed_in
    suffix = uuid.uuid4().hex[:8]
    username = f"agtest{suffix}"
    created = {}

    def remove():
        try:
            if created.get("id"):
                api.admin("POST", "/user/delete", json={"id": created["id"]})
                return
            rows = api.admin("POST", "/user/search")
            match = next((row for row in rows if row["username"] == username), None)
            if match:
                api.admin("POST", "/user/delete", json={"id": match["id"]})
        except AssertionError as error:
            text = str(error).lower()
            if "exist" not in text and "существ" not in text and "not found" not in text:
                raise

    cleanup.add(remove)
    driver.get(f"{WEB}/settings?tab=users")
    _wait(driver).until(EC.element_to_be_clickable((By.XPATH, "//button[contains(., 'New user')]"))).click()
    values = {
        "Username": username,
        "Name": "Release test",
        "Email": f"{username}@example.com",
        "Telegram username": username,
    }
    for label, value in values.items():
        field = driver.find_element(By.XPATH, f"//label[starts-with(normalize-space(.), '{label}')]/input")
        field.clear()
        field.send_keys(value)
    driver.find_element(By.XPATH, "//form[contains(@class,'settings-form')]//button[@type='submit']").click()
    _wait(driver).until(lambda d: username in d.find_element(By.TAG_NAME, "body").text)
    rows = api.admin("POST", "/user/search")
    match = next(row for row in rows if row["username"] == username)
    created["id"] = match["id"]
    driver.find_element(By.XPATH, f"//button[contains(@class,'user-row') and contains(., '{username}')]").click()
    _wait(driver).until(EC.element_to_be_clickable((By.XPATH, "//button[contains(., 'Delete')]"))).click()
    _wait(driver).until(lambda d: username not in d.find_element(By.TAG_NAME, "body").text)
