"""Test which submit method actually SENDS on free copilot.com.
Paste text, try a method, then check if the composer cleared (=> sent)."""
from __future__ import annotations

import time

import pyperclip
from selenium.webdriver import ActionChains
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys

from config.settings import settings
from src.summarizer.copilot_selenium import CopilotSeleniumSummarizer

from pathlib import Path as _P
from src.pdf_source import extract_text as _xt
_pdftxt = _xt(settings.pdf_input_dir / "sample_q3_report.pdf")
MSG = (
    "Neeche PDF report ka text diya hai. Ek executive summary do STRICT JSON "
    "format me in keys ke saath: title, report_date, executive_overview, "
    "key_points (list), risks (list), recommendations (list), "
    "financial_highlights (list). Sirf JSON do.\n\n"
    "===== PDF REPORT TEXT START =====\n" + _pdftxt + "\n===== PDF REPORT TEXT END ====="
)


def composer_text(d):
    try:
        el = d.find_element(By.CSS_SELECTOR, settings.copilot_prompt_selector)
        return (el.text or "").strip()
    except Exception:
        return "<none>"


def paste(d):
    el = d.find_element(By.CSS_SELECTOR, settings.copilot_prompt_selector)
    el.click()
    el.send_keys(Keys.CONTROL, "a")
    el.send_keys(Keys.DELETE)
    pyperclip.copy(MSG)
    el.send_keys(Keys.CONTROL, "v")
    time.sleep(1.5)


def main():
    summ = CopilotSeleniumSummarizer()
    d = summ._driver
    try:
        summ._open_copilot()
        time.sleep(2)

        # Method A: real mouse click via ActionChains
        paste(d)
        print("before A:", repr(composer_text(d))[:60])
        btn = d.find_element(By.CSS_SELECTOR, settings.copilot_send_button_selector)
        ActionChains(d).move_to_element(btn).pause(0.2).click().perform()
        time.sleep(3)
        print("after  A (actionchains click):", repr(composer_text(d))[:60])
        if composer_text(d) in ("", "<none>"):
            print(">>> METHOD A WORKED (composer cleared)")
            time.sleep(4)
            d.save_screenshot(str(settings.screenshot_dir / "send_test_A.png"))
            return

        # Method B: Enter key
        paste(d)
        el = d.find_element(By.CSS_SELECTOR, settings.copilot_prompt_selector)
        el.send_keys(Keys.ENTER)
        time.sleep(3)
        print("after  B (enter):", repr(composer_text(d))[:60])
        if composer_text(d) in ("", "<none>"):
            print(">>> METHOD B WORKED")
            d.save_screenshot(str(settings.screenshot_dir / "send_test_B.png"))
            return

        # Method C: dispatch full pointer event sequence via JS on the button
        paste(d)
        btn = d.find_element(By.CSS_SELECTOR, settings.copilot_send_button_selector)
        d.execute_script(
            """
            const b = arguments[0];
            for (const t of ['pointerover','pointerenter','pointerdown','mousedown',
                             'pointerup','mouseup','click']) {
              b.dispatchEvent(new PointerEvent(t, {bubbles:true, cancelable:true, view:window}));
            }
            """,
            btn,
        )
        time.sleep(3)
        print("after  C (pointer events):", repr(composer_text(d))[:60])
        if composer_text(d) in ("", "<none>"):
            print(">>> METHOD C WORKED")
            d.save_screenshot(str(settings.screenshot_dir / "send_test_C.png"))
            return

        print(">>> NONE worked - free Copilot is blocking automated send.")
        d.save_screenshot(str(settings.screenshot_dir / "send_test_fail.png"))
    finally:
        time.sleep(1)
        summ.close()


if __name__ == "__main__":
    main()
