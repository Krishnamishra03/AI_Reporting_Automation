"""Paste a short message, then dump the enabled buttons so we can find the real
Send (up-arrow) button's selector."""
from __future__ import annotations

import json
import time

import pyperclip
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys

from config.settings import settings
from src.summarizer.copilot_selenium import CopilotSeleniumSummarizer


def main():
    summ = CopilotSeleniumSummarizer()
    d = summ._driver
    try:
        summ._open_copilot()
        time.sleep(2)
        composer = d.find_element(By.CSS_SELECTOR, settings.copilot_prompt_selector)
        composer.click()
        pyperclip.copy("Test message to reveal the send button.")
        composer.send_keys(Keys.CONTROL, "a")
        composer.send_keys(Keys.DELETE)
        composer.send_keys(Keys.CONTROL, "v")
        time.sleep(2)
        d.save_screenshot(str(settings.screenshot_dir / "find_send.png"))

        out = []
        for i, el in enumerate(d.find_elements(By.CSS_SELECTOR, "button")):
            try:
                if not el.is_displayed():
                    continue
                html = el.get_attribute("outerHTML") or ""
                out.append({
                    "i": i,
                    "aria": el.get_attribute("aria-label"),
                    "title": el.get_attribute("title"),
                    "testid": el.get_attribute("data-testid"),
                    "type": el.get_attribute("type"),
                    "enabled": el.is_enabled(),
                    "x": round(el.rect["x"]), "y": round(el.rect["y"]),
                    "has_svg": "<svg" in html,
                    "html_head": html[:120],
                })
            except Exception:
                pass
        # Likely send: bottom-right, enabled, has svg
        out.sort(key=lambda b: (-b["y"], -b["x"]))
        from pathlib import Path
        Path("logs/send_buttons.json").write_text(
            json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
        # Print just the bottom-most (likely send) candidates.
        print(json.dumps(out[:6], indent=2, ensure_ascii=False))
    finally:
        time.sleep(1)
        summ.close()


if __name__ == "__main__":
    main()
