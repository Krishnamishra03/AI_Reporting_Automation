"""
Inspect the copilot.com composer: find the "+" (add/attach) button, click it,
and capture the file <input> that appears so we can set the right selectors.

Writes logs/plus_report.json and a couple of screenshots.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.common.by import By

from config.settings import settings


def build_driver():
    opts = webdriver.EdgeOptions()
    opts.add_argument(f"--user-data-dir={settings.browser_user_data_dir}")
    opts.add_argument("--start-maximized")
    return webdriver.Edge(options=opts)


def dump_file_inputs(driver):
    out = []
    for el in driver.find_elements(By.CSS_SELECTOR, 'input[type="file"]'):
        out.append({
            "aria_label": el.get_attribute("aria-label"),
            "accept": el.get_attribute("accept"),
            "class": el.get_attribute("class"),
            "outerHTML": (el.get_attribute("outerHTML") or "")[:300],
        })
    return out


def dump_buttons(driver):
    out = []
    for i, el in enumerate(driver.find_elements(By.CSS_SELECTOR, "button")):
        try:
            if not el.is_displayed():
                continue
            rect = el.rect
            out.append({
                "i": i,
                "aria": el.get_attribute("aria-label"),
                "title": el.get_attribute("title"),
                "testid": el.get_attribute("data-testid"),
                "text": (el.text or "").strip()[:30],
                "x": round(rect["x"]), "y": round(rect["y"]),
            })
        except Exception:
            pass
    return out


def main():
    settings.screenshot_dir.mkdir(parents=True, exist_ok=True)
    driver = build_driver()
    report = {}
    try:
        driver.get(settings.copilot_url)
        # wait for composer
        for _ in range(60):
            if driver.find_elements(By.CSS_SELECTOR, settings.copilot_prompt_selector):
                break
            time.sleep(1)
        time.sleep(2)
        report["file_inputs_before"] = dump_file_inputs(driver)
        report["buttons"] = dump_buttons(driver)
        driver.save_screenshot(str(settings.screenshot_dir / "plus_before.png"))

        # Heuristic: the add/attach button sits at the bottom-left of the composer.
        # Try candidates by aria-label keywords first, then the lowest-left button.
        keywords = ("add", "attach", "upload", "plus", "file", "image", "photo")
        candidate = None
        for b in report["buttons"]:
            label = " ".join(str(b.get(k) or "") for k in ("aria", "title", "testid")).lower()
            if any(k in label for k in keywords):
                candidate = b
                break
        report["candidate_by_label"] = candidate

        clicked = None
        buttons = driver.find_elements(By.CSS_SELECTOR, "button")
        if candidate is not None:
            try:
                buttons[candidate["i"]].click()
                clicked = candidate
            except Exception as e:
                report["click_error"] = str(e)
        if clicked is None:
            # fallback: lowest + leftmost displayed button in the right half (composer area)
            disp = [b for b in report["buttons"] if b["x"] > 600]
            disp.sort(key=lambda b: (-b["y"], b["x"]))
            if disp:
                try:
                    buttons[disp[0]["i"]].click()
                    clicked = disp[0]
                except Exception as e:
                    report["fallback_click_error"] = str(e)
        report["clicked"] = clicked
        time.sleep(2)
        driver.save_screenshot(str(settings.screenshot_dir / "plus_after.png"))
        report["file_inputs_after"] = dump_file_inputs(driver)

        # Any menu items that appeared (for info)
        menu = []
        for el in driver.find_elements(By.CSS_SELECTOR, '[role="menuitem"], [role="menu"] button, li'):
            try:
                t = (el.text or "").strip()
                if t:
                    menu.append(t[:40])
            except Exception:
                pass
        report["menu_items"] = menu[:20]

        Path(settings.screenshot_dir.parent / "plus_report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(json.dumps(report, indent=2, ensure_ascii=False))
    finally:
        time.sleep(1)
        driver.quit()


if __name__ == "__main__":
    main()
