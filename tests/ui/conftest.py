"""Chrome fixtures shared by the UI suite. Headless unless ALLGREEN_UI_HEADED=1."""

import os

import pytest
from selenium import webdriver
from selenium.common.exceptions import StaleElementReferenceException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from tests.conftest import WEB, Api, _claims, _pin_from_database


def wait(driver, seconds: int = 20):
    return WebDriverWait(driver, seconds)


def click_when_stable(driver, locator, seconds: int = 20):
    """The health board redraws cards, so a found element can go stale before the click."""
    deadline_wait = wait(driver, seconds)

    def _click(current):
        try:
            element = current.find_element(*locator)
            if not element.is_displayed() or not element.is_enabled():
                return False
            element.click()
            return True
        except StaleElementReferenceException:
            return False

    deadline_wait.until(_click)


def sign_in(driver, pin: str, username: str = "admin"):
    driver.get(WEB)
    field = wait(driver).until(
        EC.presence_of_element_located((By.CSS_SELECTOR, "input[name='username'], input[autocomplete='username']"))
    )
    field.clear()
    field.send_keys(username)
    for digit in pin:
        wait(driver).until(EC.element_to_be_clickable((By.XPATH, f"//button[normalize-space()='{digit}']"))).click()
    wait(driver).until(EC.element_to_be_clickable((By.CSS_SELECTOR, "button.login-submit"))).click()
    wait(driver).until(
        lambda d: "Sign in" not in d.find_element(By.TAG_NAME, "body").text or "Health" in d.title
    )


def _chrome():
    options = Options()
    if os.environ.get("ALLGREEN_UI_HEADED") != "1":
        options.add_argument("--headless=new")
    options.add_argument("--window-size=1400,1000")
    options.add_argument("--window-position=80,60")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    driver = webdriver.Chrome(options=options)
    driver.execute_cdp_cmd(
        "Page.addScriptToEvaluateOnNewDocument",
        {"source": """
            window.confirm = () => true;
            const hideDevtools = () => {
                document.querySelectorAll('nuxt-devtools-frame, #nuxt-devtools-container, #nuxt-devtools-anchor')
                    .forEach((el) => {
                        el.style.setProperty('display', 'none', 'important');
                        el.style.setProperty('pointer-events', 'none', 'important');
                    });
            };
            const start = () => {
                hideDevtools();
                new MutationObserver(hideDevtools).observe(document.documentElement, { childList: true, subtree: true });
            };
            if (document.documentElement) start();
            else document.addEventListener('readystatechange', start);
        """},
    )
    return driver


@pytest.fixture
def browser():
    driver = _chrome()
    try:
        yield driver
    finally:
        driver.quit()


@pytest.fixture
def signed_in(browser):
    """One sign-in. Later API calls use this page's session, which replaced any earlier one."""
    sign_in(browser, _pin_from_database("admin"))
    token = browser.execute_script("return localStorage.getItem('jwtToken')")
    client = Api(token, _claims(token)["sessionToken"])
    return browser, client
