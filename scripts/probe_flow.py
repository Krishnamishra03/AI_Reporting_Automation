"""
Probe the full Copilot flow robustly and find the response container selector.

Handles the OAuth redirect dance (waits for the URL to settle on the Copilot
domain) and tolerates StaleElementReference while the SPA re-renders. Uploads the
sample PDF, sends the real prompt, waits for an answer, then reports which
candidate selectors contain the AI response. Saves a screenshot.

Run:
    python -m scripts.probe_flow
"""

from __future__ import annotations

import time
from pathlib import Path

from selenium import webdriver
from selenium.common.exceptions import StaleElementReferenceException, WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys

from config.settings import settings

SAMPLE_PDF = Path("data/input/sample_q3_report.pdf").resolve()
LOGIN_MARKERS = ("login.microsoftonline", "login.live.com", "/oauth2/", "/landingv2", "/common/oauth2")

CANDIDATES = {
    "role=article": "[role='article']",
    "data-testid*=message": "[data-testid*='message' i]",
    "class*=message": "[class*='message' i]",
    "class*=response": "[class*='response' i]",
    "class*=markdown": "[class*='markdown' i]",
    "class*=prose": "[class*='prose' i]",
    "class*=turn": "[class*='turn' i]",
    "data-content=ai-message": "[data-content='ai-message']",
}


def build_driver():
    opts = webdriver.EdgeOptions()
    opts.add_argument(f"--user-data-dir={settings.browser_user_data_dir}")
    opts.add_argument("--start-maximized")
    return webdriver.Edge(options=opts)


def on_login_page(url: str) -> bool:
    return any(m in url for m in LOGIN_MARKERS)


def wait_for_composer(driver, selector, timeout=150):
    """Wait through OAuth redirects for a visible composer; tolerate staleness."""
    end = time.time() + timeout
    while time.time() < end:
        url = driver.current_url
        if on_login_page(url):
            time.sleep(2)
            continue
        try:
            for e in driver.find_elements(By.CSS_SELECTOR, selector):
                try:
                    if e.is_displayed():
                        return e
                except StaleElementReferenceException:
                    continue
        except (StaleElementReferenceException, WebDriverException):
            pass
        time.sleep(2)
    return None


def last_text(driver, sel):
    try:
        els = []
        for e in driver.find_elements(By.CSS_SELECTOR, sel):
            try:
                if e.is_displayed():
                    els.append(e)
            except StaleElementReferenceException:
                continue
        if not els:
            return 0, ""
        return len(els), (els[-1].text or "").strip()
    except (StaleElementReferenceException, WebDriverException) as exc:
        return -1, f"ERR {exc}"


def main() -> None:
    settings.ensure_dirs()
    prompt = settings.load_prompt()
    driver = build_driver()
    driver.get(settings.copilot_url)
    print("Navigated. Waiting for auth to settle and composer to appear...")

    composer = wait_for_composer(driver, settings.copilot_prompt_selector, timeout=150)
    print("Settled URL:", driver.current_url)
    if not composer:
        print("FAIL: composer not found. Title:", driver.title)
        driver.save_screenshot("logs/probe_nocomposer.png")
        driver.quit()
        return
    print("OK: composer found")

    # Upload
    file_inputs = driver.find_elements(By.CSS_SELECTOR, settings.copilot_file_input_selector)
    if not file_inputs:
        print("FAIL: file input not found with", settings.copilot_file_input_selector)
        driver.save_screenshot("logs/probe_nofileinput.png")
        driver.quit()
        return
    file_inputs[0].send_keys(str(SAMPLE_PDF))
    print("OK: sent file to input; waiting for attachment to register...")
    time.sleep(10)

    # Type prompt (re-find composer in case of re-render)
    composer = driver.find_element(By.CSS_SELECTOR, settings.copilot_prompt_selector)
    composer.click()
    composer.send_keys(prompt)
    print("OK: typed prompt")
    time.sleep(2)

    # Send
    sent = False
    for b in driver.find_elements(By.CSS_SELECTOR, settings.copilot_send_button_selector):
        try:
            if b.is_displayed() and b.is_enabled():
                b.click()
                sent = True
                break
        except StaleElementReferenceException:
            continue
    if not sent:
        composer.send_keys(Keys.ENTER)
    print("OK: submitted (used send button:", sent, ")")

    # Poll for response
    print("Polling for response (up to 150s)...")
    for i in range(30):
        time.sleep(5)
        parts = []
        for name, sel in CANDIDATES.items():
            n, t = last_text(driver, sel)
            parts.append(f"{name}={n}:{len(t) if isinstance(t, str) else t}")
        print(f"[{(i+1)*5:3}s]", " | ".join(parts))

    driver.save_screenshot("logs/probe_screenshot.png")
    print("\n=== FINAL SNIPPETS ===")
    for name, sel in CANDIDATES.items():
        n, t = last_text(driver, sel)
        snippet = t[:400] if isinstance(t, str) else t
        print(f"\n--- {name} ({sel}) count={n} ---\n{snippet}")

    time.sleep(2)
    driver.quit()


if __name__ == "__main__":
    main()
