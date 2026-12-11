"""Diagnose why send is blocked: upload file, then dump send-button state & page hints."""
from __future__ import annotations

import time
from pathlib import Path

from selenium import webdriver
from selenium.common.exceptions import StaleElementReferenceException
from selenium.webdriver.common.by import By

from config.settings import settings

SAMPLE_PDF = Path("data/input/sample_q3_report.pdf").resolve()
LOGIN = ("login.microsoftonline", "login.live.com", "/oauth2/", "/landingv2")


def main():
    opts = webdriver.EdgeOptions()
    opts.add_argument(f"--user-data-dir={settings.browser_user_data_dir}")
    opts.add_argument("--start-maximized")
    d = webdriver.Edge(options=opts)
    d.get(settings.copilot_url)

    # wait composer through auth
    composer = None
    end = time.time() + 120
    while time.time() < end:
        if any(m in d.current_url for m in LOGIN):
            time.sleep(2); continue
        els = d.find_elements(By.CSS_SELECTOR, settings.copilot_prompt_selector)
        els = [e for e in els if _disp(e)]
        if els:
            composer = els[0]; break
        time.sleep(2)
    if not composer:
        print("no composer"); d.quit(); return

    fi = d.find_elements(By.CSS_SELECTOR, settings.copilot_file_input_selector)
    fi[0].send_keys(str(SAMPLE_PDF))
    print("uploaded; waiting 10s")
    time.sleep(10)
    composer = d.find_element(By.CSS_SELECTOR, settings.copilot_prompt_selector)
    composer.click(); composer.send_keys("Summarize this PDF in 3 bullet points.")
    time.sleep(3)

    print("\n=== ALL BUTTONS (aria-label | enabled | title | text) ===")
    for b in d.find_elements(By.TAG_NAME, "button"):
        try:
            al = b.get_attribute("aria-label")
            ti = b.get_attribute("title")
            dis = b.get_attribute("disabled")
            txt = (b.text or "")[:30]
            if al or ti or txt:
                print(f"  aria={al!r} enabled={b.is_enabled()} disabled={dis!r} title={ti!r} text={txt!r}")
        except StaleElementReferenceException:
            continue

    # search page text for blocking hints
    body = d.find_element(By.TAG_NAME, "body").text
    for kw in ("Remove attachments", "Upgrade", "limit", "not available", "sign in", "Pro"):
        if kw.lower() in body.lower():
            print(f"PAGE MENTIONS: {kw!r}")

    d.save_screenshot("logs/inspect_send.png")
    time.sleep(2); d.quit()


def _disp(e):
    try:
        return e.is_displayed()
    except Exception:
        return False


if __name__ == "__main__":
    main()
