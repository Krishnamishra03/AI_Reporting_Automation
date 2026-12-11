"""
One-time Copilot login helper.

Opens a browser using the SAME persistent profile the pipeline uses, navigates
to Copilot, and waits for you to log in. Once it detects the message composer
(meaning you're logged in and the page is ready), it confirms and exits. Your
session is then saved in the profile folder, so the pipeline runs logged in.

Run:
    python -m scripts.login_copilot
"""

from __future__ import annotations

import time

from selenium import webdriver
from selenium.webdriver.common.by import By

from config.settings import settings


def build_driver():
    profile_dir = str(settings.browser_user_data_dir)
    if settings.browser == "chrome":
        opts = webdriver.ChromeOptions()
        opts.add_argument(f"--user-data-dir={profile_dir}")
        opts.add_argument("--start-maximized")
        return webdriver.Chrome(options=opts)
    opts = webdriver.EdgeOptions()
    opts.add_argument(f"--user-data-dir={profile_dir}")
    opts.add_argument("--start-maximized")
    return webdriver.Edge(options=opts)


def main() -> None:
    settings.ensure_dirs()
    print(f"Opening {settings.copilot_url}")
    print("Log in to Copilot in the window that opens. Waiting up to 5 minutes...")
    driver = build_driver()
    driver.get(settings.copilot_url)

    deadline = time.time() + 300  # 5 minutes to log in
    found = False
    while time.time() < deadline:
        try:
            els = driver.find_elements(By.CSS_SELECTOR, settings.copilot_prompt_selector)
            if els and any(e.is_displayed() for e in els):
                found = True
                break
        except Exception:
            pass
        time.sleep(3)

    if found:
        print("SUCCESS: composer detected — you are logged in. Session saved.")
    else:
        print("TIMEOUT: composer not detected. Either you didn't finish logging in, "
              "or COPILOT_PROMPT_SELECTOR needs updating in .env.")
    time.sleep(2)
    driver.quit()


if __name__ == "__main__":
    main()
