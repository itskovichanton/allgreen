"""Further browser walks: sign-out, a reader, service page, appearance, health filters, cancel.

Every created row is removed through the API of the browser session. Decor choices live in
this browser only and disappear when Chrome closes.
"""

import uuid

import pytest
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC

from tests.conftest import USERNAME, WEB, _pin_from_database, grant_console_login, open_session, psql
from tests.local import delete_test_machine, free_local_ips, machine_body, new_test_machine_name
from tests.ui.conftest import click_when_stable, sign_in, wait

pytestmark = pytest.mark.ui


def _body(driver) -> str:
    return driver.find_element(By.TAG_NAME, "body").text


def _sign_out(driver):
    wait(driver).until(EC.element_to_be_clickable((By.CSS_SELECTOR, "button[aria-label='User menu']"))).click()
    wait(driver).until(EC.element_to_be_clickable((By.XPATH, "//button[normalize-space()='Sign out'] | //a[normalize-space()='Sign out']"))).click()
    wait(driver).until(EC.presence_of_element_located((By.CSS_SELECTOR, "button.login-submit")))


def test_wrong_pin_stays_on_the_form(browser):
    driver = browser
    driver.get(WEB)
    field = wait(driver).until(EC.presence_of_element_located((By.CSS_SELECTOR, "input[autocomplete='username']")))
    field.send_keys("admin")
    for digit in "000000":
        wait(driver).until(EC.element_to_be_clickable((By.XPATH, f"//button[normalize-space()='{digit}']"))).click()
    wait(driver).until(EC.element_to_be_clickable((By.CSS_SELECTOR, "button.login-submit"))).click()
    wait(driver).until(EC.visibility_of_element_located((By.CSS_SELECTOR, ".login-error")))
    assert driver.execute_script("return localStorage.getItem('jwtToken')") in (None, "")
    assert driver.find_element(By.CSS_SELECTOR, "button.login-submit")


def test_sign_out_returns_to_the_form_and_sign_in_again(signed_in):
    driver, _client = signed_in
    _sign_out(driver)
    assert driver.find_elements(By.CSS_SELECTOR, ".login-decor")
    sign_in(driver, _pin_from_database("admin"))
    assert "Health" in driver.title or "Sign in" not in _body(driver)


def test_reader_sees_limits_but_cannot_save(browser):
    admin = open_session(USERNAME, _pin_from_database(USERNAME))
    suffix = uuid.uuid4().hex[:8]
    username = f"agtest{suffix}"
    pin = f"{uuid.uuid4().int % 1_000_000:06d}"
    created = admin.admin("POST", "/user/create", json={
        "username": username,
        "name": "Release reader",
        "email": f"{username}@example.com",
        "telegram_username": username,
        "role": "user",
        "permissions": ["read_health"],
    })
    grant_console_login(created["id"], pin)
    try:
        sign_in(browser, pin, username)
        browser.get(f"{WEB}/")
        title = wait(browser).until(EC.element_to_be_clickable((
            By.XPATH, "//h3[contains(@class,'item-title') and contains(., 'EXAMPLE')]"
        )))
        title.click()
        wait(browser).until(EC.visibility_of_element_located((By.CSS_SELECTOR, ".limits-modal")))
        save = browser.find_element(By.CSS_SELECTOR, "button.limits-btn--save")
        assert save.get_attribute("disabled") is not None
    finally:
        psql(f"DELETE FROM quick_access WHERE user_id = {int(created['id'])}")
        admin.adopt(open_session(USERNAME, _pin_from_database(USERNAME)))
        try:
            admin.admin("POST", "/user/delete", json={"id": created["id"]})
        except AssertionError as error:
            if "exist" not in str(error).lower() and "существ" not in str(error).lower():
                raise


def test_service_page_shows_files_and_cancel_keeps_the_title(signed_in):
    driver, client = signed_in
    def article(rows):
        found = []
        for row in rows if isinstance(rows, list) else []:
            if str(row.get("name", "")).lower() != "example":
                continue
            found.append({
                "title": row.get("title"),
                "description": row.get("description"),
                "repo": row.get("repo") or row.get("repository"),
            })
        return found

    before = article(client.admin("POST", "/service/search", json={"name": "example", "short": False}))
    driver.get(f"{WEB}/service-info/example")
    wait(driver).until(lambda d: "Files" in _body(d) and "Team" in _body(d))
    wait(driver).until(EC.element_to_be_clickable((By.XPATH, "//div[contains(@class,'toolbar-actions')]//button[contains(., 'edit')]"))).click()
    title = wait(driver).until(EC.presence_of_element_located((By.CSS_SELECTOR, "input[maxlength='200']")))
    driver.execute_script(
        "arguments[0].value = 'SHOULD NOT SAVE'; arguments[0].dispatchEvent(new Event('input', {bubbles:true}));",
        title,
    )
    wait(driver).until(EC.element_to_be_clickable((By.XPATH, "//button[contains(., 'cancel')]"))).click()
    wait(driver).until(lambda d: "SHOULD NOT SAVE" not in _body(d))
    after = article(client.admin("POST", "/service/search", json={"name": "example", "short": False}))
    assert after == before

    wait(driver).until(EC.element_to_be_clickable((By.CSS_SELECTOR, ".toolbar-actions .sync-btn"))).click()
    dialog = wait(driver).until(EC.visibility_of_element_located((By.CSS_SELECTOR, ".sync-modal")))
    assert "Soft sync" in dialog.text and "Hard sync" in dialog.text
    dialog.find_element(By.XPATH, ".//button[normalize-space()='Cancel']").click()
    wait(driver).until(lambda d: not d.find_elements(By.CSS_SELECTOR, ".sync-modal"))
    assert article(client.admin("POST", "/service/search", json={"name": "example", "short": False})) == before


def test_appearance_persists_and_the_sign_in_page_keeps_its_decor(signed_in):
    driver, _client = signed_in
    driver.get(f"{WEB}/settings?tab=appearance")
    box = wait(driver).until(EC.presence_of_element_located((By.CSS_SELECTOR, ".decor-toggle input")))
    if box.is_selected():
        box.click()
    wait(driver).until(lambda d: not d.find_elements(By.CSS_SELECTOR, ".shell-decor"))
    driver.refresh()
    box = wait(driver).until(EC.presence_of_element_located((By.CSS_SELECTOR, ".decor-toggle input")))
    assert not box.is_selected()
    assert not driver.find_elements(By.CSS_SELECTOR, ".shell-decor")
    _sign_out(driver)
    assert driver.find_elements(By.CSS_SELECTOR, ".login-decor")


def test_health_search_errors_only_and_the_two_dialogs(signed_in):
    driver, _client = signed_in
    driver.get(f"{WEB}/")
    wait(driver).until(EC.presence_of_element_located((
        By.XPATH, "//h3[contains(@class,'item-title') and contains(., 'EXAMPLE')]"
    )))
    search = driver.find_element(By.CSS_SELECTOR, "input[placeholder='Search services...']")
    search.send_keys("zzzz-no-such-plaque")
    wait(driver).until(lambda d: not d.find_elements(By.CSS_SELECTOR, "h3.item-title"))
    driver.execute_script(
        "arguments[0].value = ''; arguments[0].dispatchEvent(new Event('input', {bubbles:true}));",
        search,
    )
    wait(driver).until(EC.presence_of_element_located((
        By.XPATH, "//h3[contains(@class,'item-title') and contains(., 'EXAMPLE')]"
    )))
    def errors_box(d):
        return d.find_element(By.XPATH, "//label[contains(., 'Problems only')]//input")

    driver.find_element(By.XPATH, "//span[normalize-space()='Problems only']").click()
    wait(driver).until(lambda d: errors_box(d).is_selected())
    driver.find_element(By.XPATH, "//span[normalize-space()='Problems only']").click()
    wait(driver).until(lambda d: not errors_box(d).is_selected())
    wait(driver).until(EC.element_to_be_clickable((
        By.XPATH, "//button[contains(@class,'service')][.//span[contains(@class,'service-name') and normalize-space()='example']]",
    ))).click()
    click_when_stable(driver, (
        By.XPATH, "//h3[contains(@class,'item-title') and contains(., 'EXAMPLE')]",
    ))
    wait(driver).until(EC.visibility_of_element_located((By.CSS_SELECTOR, ".limits-modal")))
    driver.find_element(By.CSS_SELECTOR, ".limits-close").click()
    wait(driver).until(EC.invisibility_of_element_located((By.CSS_SELECTOR, ".limits-modal")))
    cards = driver.find_elements(By.CSS_SELECTOR, "h3.item-title")
    machine = next((card for card in cards if "Machine " in card.text), None)
    if machine is None:
        return
    driver.execute_script("arguments[0].scrollIntoView({block:'center'})", machine)
    machine.click()
    wait(driver).until(EC.visibility_of_element_located((By.CSS_SELECTOR, ".modal-title")))
    assert not driver.find_elements(By.CSS_SELECTOR, ".limits-modal")
    driver.find_element(By.CSS_SELECTOR, "button.modal-close").click()


def test_cancel_on_the_machine_form_and_on_delete(signed_in):
    driver, client = signed_in
    free = free_local_ips(client.admin("POST", "/machine/search"), 2)
    if len(free) < 2:
        pytest.skip("Two unused addresses of this Mac are needed")
    ip, other = free
    name = new_test_machine_name()
    username = f"agtest{uuid.uuid4().hex[:8]}"
    created = {}
    try:
        client.admin("POST", "/machine/save", json=machine_body(ip, name))
        created.update(client.admin("POST", "/user/create", json={
            "username": username,
            "name": "Release test",
            "email": f"{username}@example.com",
            "telegram_username": username,
            "role": "user",
            "permissions": [],
        }))
        driver.get(f"{WEB}/machines/{ip}")
        wait(driver).until(EC.element_to_be_clickable((By.XPATH, "//button[contains(., 'edit')]"))).click()
        name_input = wait(driver).until(EC.presence_of_element_located((By.CSS_SELECTOR, ".edit-form input")))
        driver.execute_script(
            "arguments[0].value = 'renamed-temporarily'; arguments[0].dispatchEvent(new Event('input', {bubbles:true}));",
            name_input,
        )
        address = driver.find_elements(By.CSS_SELECTOR, ".edit-form input")[1]
        driver.execute_script(
            "arguments[0].value = arguments[1]; arguments[0].dispatchEvent(new Event('input', {bubbles:true}));",
            address,
            other,
        )
        wait(driver).until(EC.element_to_be_clickable((By.CSS_SELECTOR, "button.tool-btn--save"))).click()
        wait(driver).until(lambda d: "Change the address?" in _body(d))
        wait(driver).until(EC.element_to_be_clickable((By.XPATH, "//div[contains(@class,'modal')]//button[normalize-space()='Cancel']"))).click()
        wait(driver).until(lambda d: "Change the address?" not in _body(d))
        assert ip in driver.current_url
        wait(driver).until(EC.element_to_be_clickable((By.XPATH, "//button[contains(., 'cancel')]"))).click()
        wait(driver).until(lambda d: name in _body(d))
        rows = client.admin("POST", "/machine/search")
        assert any(row["ip"] == ip and row["name"] == name for row in rows)
        assert all(row["ip"] != other for row in rows), "a cancelled address change must not move the row"

        driver.get(f"{WEB}/settings?tab=users")
        wait(driver).until(EC.element_to_be_clickable((By.XPATH, f"//button[contains(@class,'user-row')][contains(., '{username}')]"))).click()
        driver.execute_script("window.confirm = () => false")
        wait(driver).until(EC.element_to_be_clickable((By.CSS_SELECTOR, "button.settings-button--danger"))).click()
        wait(driver, 5).until(lambda d: username in _body(d))
        found = client.admin("POST", "/user/search")
        assert any(row["username"] == username for row in found)
    finally:
        delete_test_machine(client, ip)
        delete_test_machine(client, other)
        if created.get("id"):
            try:
                client.admin("POST", "/user/delete", json={"id": created["id"]})
            except AssertionError as error:
                if "exist" not in str(error).lower() and "существ" not in str(error).lower():
                    raise


def test_second_visit_to_machines_uses_the_cached_list(signed_in):
    driver, _client = signed_in
    driver.get(f"{WEB}/machines")
    wait(driver).until(lambda d: "Loading machines" not in _body(d) and "local-agent" in _body(d))
    cached = driver.execute_script("return sessionStorage.getItem('allgreen-machines-list')")
    assert cached
    driver.get(f"{WEB}/service-info")
    wait(driver).until(lambda d: "service" in _body(d).lower() or "Services" in _body(d))
    driver.get(f"{WEB}/machines")
    wait(driver, 3).until(lambda d: "local-agent" in _body(d))
    assert driver.execute_script("return sessionStorage.getItem('allgreen-machines-list')")
