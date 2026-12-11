"""
Inspect the live Copilot page to discover the correct CSS selectors.

Opens Copilot with the saved login profile, waits a few seconds for the page,
then dumps the candidate elements we care about:
  - file inputs
  - textareas / contenteditable composers
  - likely send buttons

Run:
    python -m scripts.inspect_copilot
"""

from __future__ import annotations

import json
import time

from selenium import webdriver
from selenium.webdriver.common.by import By

from config.settings import settings


def build_driver():
    profile_dir = str(settings.browser_user_data_dir)
    opts = webdriver.EdgeOptions()
    opts.add_argument(f"--user-data-dir={profile_dir}")
    opts.add_argument("--start-maximized")
    return webdriver.Edge(options=opts)


def describe(el):
    try:
        return {
            "tag": el.tag_name,
            "type": el.get_attribute("type"),
            "id": el.get_attribute("id"),
            "class": (el.get_attribute("class") or "")[:120],
            "aria_label": el.get_attribute("aria-label"),
            "placeholder": el.get_attribute("placeholder"),
            "data_testid": el.get_attribute("data-testid"),
            "contenteditable": el.get_attribute("contenteditable"),
            "text": (el.text or "")[:40],
            "displayed": el.is_displayed(),
        }
    except Exception as exc:
        return {"error": str(exc)}


def main() -> None:
    driver = build_driver()
    driver.get(settings.copilot_url)
    print("Loaded:", driver.current_url)
    time.sleep(12)  # let the SPA render
    print("Final URL:", driver.current_url)
    print("Page title:", driver.title)

    report = {"url": driver.current_url, "title": driver.title}

    report["file_inputs"] = [describe(e) for e in driver.find_elements(By.CSS_SELECTOR, "input[type='file']")]
    report["textareas"] = [describe(e) for e in driver.find_elements(By.TAG_NAME, "textarea")]
    report["contenteditable"] = [
        describe(e) for e in driver.find_elements(By.CSS_SELECTOR, "[contenteditable='true']")
    ]
    # Buttons that look like send / attach
    buttons = driver.find_elements(By.TAG_NAME, "button")
    interesting = []
    for b in buttons:
        label = ((b.get_attribute("aria-label") or "") + " " + (b.text or "")).lower()
        if any(k in label for k in ("send", "submit", "attach", "upload", "add", "file", "paperclip")):
            interesting.append(describe(b))
    report["candidate_buttons"] = interesting
    report["total_buttons"] = len(buttons)

    with open("logs/copilot_dom_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    print("REPORT WRITTEN: logs/copilot_dom_report.json")
    print(json.dumps(report, indent=2, ensure_ascii=False))

    time.sleep(2)
    driver.quit()


if __name__ == "__main__":
    main()
