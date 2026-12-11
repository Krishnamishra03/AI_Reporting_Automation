"""
Assisted, surface-agnostic Copilot setup.

Opens the persistent-profile browser so YOU can sign in to whichever Copilot you
use (personal or work) and navigate to a chat page that supports file upload.
The script then auto-detects a working composer + file-input + send button and
writes the correct selectors to logs/detected_copilot.json.

It skips login pages and the signed-out "unauth" composer, so it only locks in
once you are actually on a usable, authenticated chat page.

Run:
    python -m scripts.assisted_setup
"""

from __future__ import annotations

import json
import time

from selenium import webdriver
from selenium.webdriver.common.by import By

from config.settings import settings

INITIAL_URL = "https://copilot.microsoft.com/"
MAX_WAIT_SECONDS = 480  # 8 minutes to sign in and reach a chat page

COMPOSER_CANDIDATES = [
    'textarea[aria-label="Ask Copilot"]',
    '[contenteditable="true"][aria-label="Message Copilot"]',
    'textarea[aria-label*="Message" i]',
    'textarea[aria-label*="Ask" i]',
    'textarea[placeholder]',
    '[contenteditable="true"]',
]
FILE_INPUT_CANDIDATES = [
    'input[type="file"][aria-label*="Upload files" i]',
    'input[type="file"][aria-label*="file" i]',
    'input[type="file"]',
]
SEND_CANDIDATES = [
    'button[aria-label="Send"]',
    'button[aria-label*="Send" i]',
    'button[data-testid*="send" i]',
    'button[type="submit"]',
]


def build_driver():
    opts = webdriver.EdgeOptions()
    opts.add_argument(f"--user-data-dir={settings.browser_user_data_dir}")
    opts.add_argument("--start-maximized")
    return webdriver.Edge(options=opts)


def first_visible_composer(driver):
    for sel in COMPOSER_CANDIDATES:
        for el in driver.find_elements(By.CSS_SELECTOR, sel):
            try:
                el_id = (el.get_attribute("id") or "").lower()
                if "unauth" in el_id:
                    continue
                if el.is_displayed():
                    return sel, el
            except Exception:
                continue
    return None, None


def first_present(driver, selectors):
    for sel in selectors:
        try:
            if driver.find_elements(By.CSS_SELECTOR, sel):
                return sel
        except Exception:
            continue
    return None


def main() -> None:
    settings.ensure_dirs()
    driver = build_driver()
    driver.get(INITIAL_URL)
    print(f"Opened {INITIAL_URL}")
    print("Sign in and open a chat that lets you attach a file. Watching for up to 8 min...")

    deadline = time.time() + MAX_WAIT_SECONDS
    detected = None
    while time.time() < deadline:
        url = driver.current_url
        if "login.microsoftonline" in url or "login.live.com" in url or "/oauth2/" in url:
            time.sleep(3)
            continue

        composer_sel, _ = first_visible_composer(driver)
        file_sel = first_present(driver, FILE_INPUT_CANDIDATES)
        if composer_sel and file_sel:
            send_sel = first_present(driver, SEND_CANDIDATES) or ""
            detected = {
                "COPILOT_URL": url,
                "COPILOT_PROMPT_SELECTOR": composer_sel,
                "COPILOT_FILE_INPUT_SELECTOR": file_sel,
                "COPILOT_SEND_BUTTON_SELECTOR": send_sel,
            }
            break
        time.sleep(3)

    if detected:
        with open("logs/detected_copilot.json", "w", encoding="utf-8") as f:
            json.dump(detected, f, indent=2)
        print("DETECTED a usable Copilot chat page:")
        print(json.dumps(detected, indent=2))
        print("Written to logs/detected_copilot.json")
    else:
        print("TIMEOUT: did not detect a usable chat page with file upload.")
        print("Last URL:", driver.current_url)

    time.sleep(3)
    driver.quit()


if __name__ == "__main__":
    main()
