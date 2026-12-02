"""Browser walk of sign-in, health limits, machines, and users.

The same steps run in Chrome. Each scenario restores what it changed through the API
as well as through the screen, so a failed click still leaves the catalog as it was.
"""

import uuid

import pytest
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from tests.conftest import WEB, Api, _claims, _pin_from_database

pytestmark = pytest.mark.ui


@pytest.fixture
def browser():
    options = Options()
    options.add_argument("--headless=new")
    options.add_argument("--window-size=1400,1000")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    driver = webdriver.Chrome(options=options)
    driver.execute_cdp_cmd(
        "Page.addScriptToEvaluateOnNewDocument",
        {"source": "window.confirm = () => true;"},
    )
    try:
        yield driver
    finally:
        driver.quit()


def _wait(driver):
    return WebDriverWait(driver, 20)


def sign_in(driver, pin: str):
    driver.get(WEB)
    username = _wait(driver).until(EC.presence_of_element_located((By.CSS_SELECTOR, "input[name='username'], input[autocomplete='username']")))
    username.clear()
    username.send_keys("admin")
    for digit in pin:
        _wait(driver).until(EC.element_to_be_clickable((By.XPATH, f"//button[normalize-space()='{digit}']"))).click()
    _wait(driver).until(EC.element_to_be_clickable((By.CSS_SELECTOR, "button.login-submit"))).click()
    _wait(driver).until(lambda d: "Sign in" not in d.find_element(By.TAG_NAME, "body").text or "Health" in d.title)


@pytest.fixture
def signed_in(browser):
    """One sign-in. Later API calls use this page's session, which replaced any earlier one."""
    sign_in(browser, _pin_from_database("admin"))
    token = browser.execute_script("return localStorage.getItem('jwtToken')")
    client = Api(token, _claims(token)["sessionToken"])
    return browser, client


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
    title = _wait(driver).until(EC.element_to_be_clickable((
        By.XPATH, "//h3[contains(@class,'item-title') and contains(., 'EXAMPLE')]",
    )))
    title.click()
    _wait(driver).until(EC.visibility_of_element_located((By.CSS_SELECTOR, ".limits-modal")))
    field = _wait(driver).until(EC.element_to_be_clickable((By.CSS_SELECTOR, ".limits-modal input")))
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
    _wait(driver).until(lambda d: "Loading machines" not in d.find_element(By.TAG_NAME, "body").text)
    body = driver.find_element(By.TAG_NAME, "body").text
    assert "Machines" in body


def test_settings_can_add_and_remove_a_machine(signed_in, cleanup):
    driver, api = signed_in
    suffix = uuid.uuid4().hex[:4]
    ip = f"10.255.{int(suffix[:2], 16) % 200 + 1}.{int(suffix[2:], 16) % 200 + 1}"
    name = f"allgreen-test-{suffix}"
    created = {"ip": ip}

    def remove():
        try:
            rows = api.admin("POST", "/machine/search")
            if any(row["ip"] == ip and str(row.get("name", "")).startswith("allgreen-test-") for row in rows):
                api.admin("POST", "/machine/delete", json={"ip": ip})
        except AssertionError as error:
            if "not found" not in str(error).lower():
                raise

    cleanup.add(remove)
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
    driver.find_element(By.XPATH, "//form[contains(@class,'settings-form')]//button[@type='submit']").click()
    _wait(driver).until(lambda d: name in d.find_element(By.TAG_NAME, "body").text)
    row = driver.find_element(By.XPATH, f"//button[contains(@class,'machine-row') and contains(., '{name}')]")
    row.click()
    _wait(driver).until(EC.element_to_be_clickable((By.XPATH, "//button[contains(., 'Delete')]"))).click()
    _wait(driver).until(lambda d: name not in d.find_element(By.TAG_NAME, "body").text)
    created.clear()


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
