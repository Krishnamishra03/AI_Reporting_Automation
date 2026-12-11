"""
Smart retry: upload PDF, WAIT for the send control to become enabled, click it,
confirm the message actually sent, then locate the response by its CONTENT and
report the exact selector of its container.

Run:
    python -m scripts.retry_send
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
LOGIN = ("login.microsoftonline", "login.live.com", "/oauth2/", "/landingv2")
# Tokens that appear ONLY in the AI answer (from the PDF), not in our prompt:
ANSWER_TOKENS = ("ACME", "48.2", "APAC", "4.3%", "1,240")


def disp(e):
    try:
        return e.is_displayed()
    except Exception:
        return False


def main():
    settings.ensure_dirs()
    prompt = settings.load_prompt()
    opts = webdriver.EdgeOptions()
    opts.add_argument(f"--user-data-dir={settings.browser_user_data_dir}")
    opts.add_argument("--start-maximized")
    d = webdriver.Edge(options=opts)
    d.get(settings.copilot_url)

    # Wait for composer through auth
    composer = None
    end = time.time() + 120
    while time.time() < end:
        if any(m in d.current_url for m in LOGIN):
            time.sleep(2); continue
        els = [e for e in d.find_elements(By.CSS_SELECTOR, settings.copilot_prompt_selector) if disp(e)]
        if els:
            composer = els[0]; break
        time.sleep(2)
    if not composer:
        print("FAIL: no composer"); d.quit(); return
    print("OK composer. URL:", d.current_url)

    # Upload
    fi = d.find_elements(By.CSS_SELECTOR, settings.copilot_file_input_selector)
    if not fi:
        print("FAIL: no file input"); d.save_screenshot("logs/retry_nofileinput.png"); d.quit(); return
    fi[0].send_keys(str(SAMPLE_PDF))
    print("Uploaded file. Letting it process (15s)...")
    time.sleep(15)

    # Type prompt
    composer = d.find_element(By.CSS_SELECTOR, settings.copilot_prompt_selector)
    composer.click(); composer.send_keys(prompt)
    print("Typed prompt.")
    time.sleep(2)

    # Poll for an ENABLED send button, click, confirm sent (composer clears)
    sent = False
    attempt_end = time.time() + 75
    while time.time() < attempt_end and not sent:
        buttons = d.find_elements(By.CSS_SELECTOR, settings.copilot_send_button_selector)
        clickable = [b for b in buttons if disp(b) and b.is_enabled()]
        if clickable:
            try:
                clickable[0].click()
            except (StaleElementReferenceException, WebDriverException):
                pass
            time.sleep(4)
            # Did it send? composer should be (near) empty now.
            try:
                ctext = d.find_element(By.CSS_SELECTOR, settings.copilot_prompt_selector).text.strip()
            except Exception:
                ctext = ""
            if len(ctext) < 20:
                sent = True
                print("SENT: composer cleared.")
                break
        # try Enter as fallback periodically
        try:
            d.find_element(By.CSS_SELECTOR, settings.copilot_prompt_selector).send_keys(Keys.ENTER)
        except Exception:
            pass
        time.sleep(3)

    if not sent:
        print("BLOCKED: could not send with attachment (free-tier limit likely).")
        body = ""
        try:
            body = d.find_element(By.TAG_NAME, "body").text
        except Exception:
            pass
        if "remove attachment" in body.lower():
            print("CONFIRMED hint on page: 'Remove attachments to send'")
        d.save_screenshot("logs/retry_blocked.png")
        d.quit(); return

    # Wait for the answer (detect by content tokens)
    print("Sent. Waiting for answer (up to 180s)...")
    found_el = None
    ans_end = time.time() + 180
    while time.time() < ans_end:
        time.sleep(5)
        try:
            body = d.find_element(By.TAG_NAME, "body").text
        except Exception:
            continue
        if any(tok in body for tok in ANSWER_TOKENS):
            # locate the element containing a token
            for tok in ANSWER_TOKENS:
                try:
                    els = d.find_elements(By.XPATH, f"//*[contains(normalize-space(.), '{tok}')]")
                    # deepest matching element
                    cand = [e for e in els if disp(e)]
                    if cand:
                        found_el = cand[-1]
                        break
                except Exception:
                    continue
            if found_el is not None:
                break

    d.save_screenshot("logs/retry_answer.png")
    if found_el is None:
        print("Sent, but no answer tokens detected in time. See logs/retry_answer.png")
        d.quit(); return

    print("ANSWER DETECTED. Walking up the DOM to find a stable container:")
    el = found_el
    for level in range(6):
        try:
            tag = el.tag_name
            cls = (el.get_attribute("class") or "")[:100]
            tid = el.get_attribute("data-testid")
            dc = el.get_attribute("data-content")
            role = el.get_attribute("role")
            tlen = len((el.text or ""))
            print(f"  L{level}: <{tag}> role={role} data-testid={tid} data-content={dc} class='{cls}' textlen={tlen}")
            el = el.find_element(By.XPATH, "..")
        except Exception as exc:
            print("  stop:", exc)
            break

    print("\nAnswer text (first 600 chars):")
    print((found_el.text or "")[:600])
    time.sleep(2)
    d.quit()


if __name__ == "__main__":
    main()
