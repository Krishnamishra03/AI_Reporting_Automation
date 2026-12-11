"""
Copilot summarizer driven by Selenium.

How it works:
  1. Opens Copilot in a REAL browser using a persistent profile folder, so your
     Microsoft login is remembered (you log in once, manually).
  2. Finds the hidden <input type="file"> and uploads the PDF via send_keys()
     (the most reliable upload method - no drag & drop needed).
  3. Types the prompt into the composer and submits it.
  4. Waits until the latest response STOPS changing for a few seconds
     (a robust "generation finished" heuristic that survives UI changes).
  5. Returns the text of the last assistant message.

IMPORTANT: Copilot's web UI changes often. The CSS selectors live in .env
(COPILOT_*_SELECTOR). If a step fails, a screenshot is saved to logs/screenshots
so you can inspect the page and update the selector.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path

from selenium import webdriver
from selenium.webdriver import ActionChains
from selenium.common.exceptions import (
    NoSuchElementException,
    StaleElementReferenceException,
    WebDriverException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from config.settings import settings
from src.summarizer.base import Summarizer, SummarizerError

log = logging.getLogger(__name__)


class CopilotSeleniumSummarizer(Summarizer):
    def __init__(self) -> None:
        self._driver = self._build_driver()

    # ---------- browser setup ----------
    def _build_driver(self):
        profile_dir = str(settings.browser_user_data_dir)
        if settings.browser == "chrome":
            opts = webdriver.ChromeOptions()
            opts.add_argument(f"--user-data-dir={profile_dir}")
            if settings.browser_headless:
                opts.add_argument("--headless=new")
            opts.add_argument("--start-maximized")
            # Selenium Manager auto-downloads the matching driver.
            return webdriver.Chrome(options=opts)
        else:
            opts = webdriver.EdgeOptions()
            opts.add_argument(f"--user-data-dir={profile_dir}")
            if settings.browser_headless:
                opts.add_argument("--headless=new")
            opts.add_argument("--start-maximized")
            return webdriver.Edge(options=opts)

    # ---------- public API ----------
    def summarize(self, pdf_path: Path, prompt: str) -> str:
        try:
            self._open_copilot()
            self._upload_pdf(pdf_path)
            self._send_prompt(prompt)
            response = self._wait_for_response()
            if not response.strip():
                raise SummarizerError("Copilot returned an empty response.")
            return response
        except SummarizerError:
            self._screenshot("summarizer_error")
            raise
        except WebDriverException as exc:
            self._screenshot("webdriver_error")
            raise SummarizerError(f"Selenium/browser error: {exc}") from exc

    def load_into_copilot(self, pdf_path: Path, prompt: str, auto_send: bool = False) -> None:
        """
        Open Copilot, attach the given PDF and type the prompt into the composer.

        Unlike summarize(), this does NOT wait for a response and does NOT close
        the browser. It is meant to be driven from the web UI: the user clicks
        "Open in Copilot", we get the PDF + prompt in front of them, and they
        review / send inside the real Copilot window themselves.

        If auto_send is True we also try to click Send (falls back to Enter),
        but a visible window is kept open either way.
        """
        try:
            self._open_copilot()
            self._upload_pdf(pdf_path)
            self._type_prompt(prompt)
            if auto_send:
                self._click_send()
        except SummarizerError:
            self._screenshot("load_error")
            raise
        except WebDriverException as exc:
            self._screenshot("load_webdriver_error")
            raise SummarizerError(f"Selenium/browser error: {exc}") from exc

    # ---------- TEXT MODE (no attachment; works on free Copilot) ----------
    def summarize_text(self, message: str) -> str:
        """
        Send a plain-text message (prompt + full PDF text) to Copilot WITHOUT
        any attachment, wait for the answer, and return it.

        Free Copilot blocks sending with an attachment ("Remove attachments to
        send"), but a plain text message sends fine - so we paste the PDF's text
        straight into the composer instead of uploading the file.
        """
        try:
            self._open_copilot()
            self._set_composer_text(message)
            if not self._click_send():
                raise SummarizerError("Could not submit the message to Copilot.")
            answer = self._capture_answer(message)
            if not answer.strip():
                raise SummarizerError("Copilot returned an empty response.")
            return answer
        except SummarizerError:
            self._screenshot("textmode_error")
            raise
        except WebDriverException as exc:
            self._screenshot("textmode_webdriver_error")
            raise SummarizerError(f"Selenium/browser error: {exc}") from exc

    def _set_composer_text(self, message: str) -> None:
        """
        Put text into the contenteditable composer via JS (send_keys is too slow
        for large text and newlines can submit early). Then fire an input event
        so the framework notices and enables the Send button.
        """
        log.info("Loading message into composer (%d chars)", len(message))
        # Let the SPA finish hydrating so the composer node doesn't go stale.
        time.sleep(2)

        # Put the message on the clipboard and PASTE it. Pasting fires a real
        # 'paste'/'input' event that Copilot's React composer registers (setting
        # innerText via JS does NOT register, so Send stays empty). Paste also
        # handles very large text instantly and keeps newlines as soft breaks
        # (they do not submit the message - only a bare Enter does).
        try:
            import pyperclip

            pyperclip.copy(message)
        except Exception as exc:  # noqa: BLE001
            raise SummarizerError(f"Could not set clipboard: {exc}") from exc

        deadline = time.time() + 15
        last_err: Exception | None = None
        while time.time() < deadline:
            try:
                composer = self._driver.find_element(
                    By.CSS_SELECTOR, settings.copilot_prompt_selector
                )
                composer.click()
                # Clear anything already there, then paste.
                composer.send_keys(Keys.CONTROL, "a")
                composer.send_keys(Keys.DELETE)
                composer.send_keys(Keys.CONTROL, "v")
                break
            except (StaleElementReferenceException, NoSuchElementException) as exc:
                last_err = exc
                time.sleep(0.6)
        else:
            raise SummarizerError("Could not type into the Copilot composer.") from last_err
        time.sleep(1.5)

    def _capture_answer(self, user_message: str) -> str:
        """
        Poll for the assistant's reply and return it once its text stops
        changing. The reply is the newest sizable text block that is NOT our own
        (very long) user message.
        """
        log.info("Waiting for Copilot's answer...")
        head = user_message[:40]
        selectors = [
            settings.copilot_response_selector,
            '[data-content="ai-message"]',
            '[data-testid*="assistant" i]',
            '[class*="assistant" i]',
            '[role="article"]',
            "article",
        ]
        deadline = time.time() + settings.copilot_response_timeout
        last_text = ""
        stable_since = None

        while time.time() < deadline:
            current = ""
            for sel in selectors:
                try:
                    els = self._driver.find_elements(By.CSS_SELECTOR, sel)
                except WebDriverException:
                    continue
                for el in reversed(els):
                    try:
                        txt = (el.text or "").strip()
                    except WebDriverException:
                        continue
                    # Skip the user bubble (contains the start of our message).
                    if len(txt) > 30 and head not in txt:
                        current = txt
                        break
                if current:
                    break

            if current and current == last_text:
                if stable_since is None:
                    stable_since = time.time()
                elif time.time() - stable_since >= settings.copilot_stable_seconds:
                    log.info("Answer stabilized (%d chars).", len(current))
                    return current
            else:
                stable_since = None
                last_text = current
            time.sleep(1)

        if last_text:
            log.warning("Timed out; returning last captured answer.")
            return last_text
        raise SummarizerError("Timed out waiting for Copilot's answer.")

    def _type_prompt(self, prompt: str) -> None:
        log.info("Typing prompt into composer (%d chars)", len(prompt))
        composer = self._driver.find_element(By.CSS_SELECTOR, settings.copilot_prompt_selector)
        composer.click()
        composer.send_keys(prompt)

    def _composer_text(self) -> str:
        try:
            el = self._driver.find_element(By.CSS_SELECTOR, settings.copilot_prompt_selector)
            return (el.text or "").replace("‌", "").strip()
        except (NoSuchElementException, StaleElementReferenceException, WebDriverException):
            return ""

    def _click_send(self) -> bool:
        """
        Click the Send button with a REAL mouse click (ActionChains) - the editor
        ignores JS .click() and Enter does not submit. We verify the message
        actually left (the composer clears) and retry a few times if not.
        """
        for attempt in range(1, 6):
            try:
                btn = self._driver.find_element(
                    By.CSS_SELECTOR, settings.copilot_send_button_selector
                )
                if btn.is_enabled() and btn.is_displayed():
                    ActionChains(self._driver).move_to_element(btn).pause(
                        0.2
                    ).click().perform()
                    log.info("Clicked Send (attempt %d)", attempt)
            except (NoSuchElementException, StaleElementReferenceException):
                pass
            except WebDriverException:
                pass
            time.sleep(2.5)
            if not self._composer_text():
                log.info("Message sent (composer cleared).")
                return True
        return not self._composer_text()

    def close(self) -> None:
        try:
            self._driver.quit()
        except Exception:
            pass

    # ---------- steps ----------
    def _open_copilot(self) -> None:
        log.info("Opening Copilot at %s", settings.copilot_url)
        self._driver.get(settings.copilot_url)
        # Give the SPA time to load. If you are NOT logged in, this is where
        # you log in manually (run with BROWSER_HEADLESS=false the first time).
        self._wait_for_composer()

    def _wait_for_composer(self):
        wait = WebDriverWait(self._driver, 60)
        try:
            return wait.until(
                EC.presence_of_element_located(
                    (By.CSS_SELECTOR, settings.copilot_prompt_selector)
                )
            )
        except WebDriverException as exc:
            raise SummarizerError(
                "Could not find the Copilot message box. Are you logged in, and is "
                "COPILOT_PROMPT_SELECTOR correct?"
            ) from exc

    def _upload_pdf(self, pdf_path: Path) -> None:
        log.info("Uploading PDF: %s", pdf_path.name)
        # Let the SPA finish hydrating; freshly-rendered nodes go stale fast.
        time.sleep(2)

        # Some UIs reveal the file input only after clicking an attach button.
        # Clicking it opens a menu and re-renders the DOM, so the button and the
        # <input> can both go stale - re-find on each attempt.
        if settings.copilot_attach_button_selector:
            clicked = False
            for _ in range(6):
                try:
                    btn = self._driver.find_element(
                        By.CSS_SELECTOR, settings.copilot_attach_button_selector
                    )
                    btn.click()
                    clicked = True
                    break
                except StaleElementReferenceException:
                    time.sleep(0.5)
                except NoSuchElementException:
                    time.sleep(0.6)
            if not clicked:
                log.warning("Attach button not clickable; assuming file input is present.")
            else:
                time.sleep(1.5)

        resolved = str(pdf_path.resolve())
        deadline = time.time() + 20
        last_err: Exception | None = None
        while time.time() < deadline:
            try:
                file_input = self._driver.find_element(
                    By.CSS_SELECTOR, settings.copilot_file_input_selector
                )
                file_input.send_keys(resolved)
                break
            except NoSuchElementException as exc:
                last_err = exc
                time.sleep(0.8)
            except StaleElementReferenceException as exc:
                last_err = exc
                time.sleep(0.5)
        else:
            raise SummarizerError(
                "Could not attach the PDF (no usable <input type=file>). Update "
                "COPILOT_FILE_INPUT_SELECTOR / COPILOT_ATTACH_BUTTON_SELECTOR."
            ) from last_err

        # Wait for the upload to register/attach to the message.
        time.sleep(settings.copilot_stable_seconds)

    def _send_prompt(self, prompt: str) -> None:
        log.info("Sending prompt (%d chars)", len(prompt))
        composer = self._driver.find_element(By.CSS_SELECTOR, settings.copilot_prompt_selector)
        composer.click()
        composer.send_keys(prompt)

        # Prefer an explicit send button; fall back to Enter.
        sent = False
        if settings.copilot_send_button_selector:
            try:
                btn = self._driver.find_element(By.CSS_SELECTOR, settings.copilot_send_button_selector)
                if btn.is_enabled():
                    btn.click()
                    sent = True
            except NoSuchElementException:
                pass
        if not sent:
            composer.send_keys(Keys.ENTER)

    def _wait_for_response(self) -> str:
        """
        Poll the last response element until its text stops changing for
        COPILOT_STABLE_SECONDS, or until the overall timeout is reached.
        """
        log.info("Waiting for Copilot to finish answering...")
        deadline = time.time() + settings.copilot_response_timeout
        last_text = ""
        stable_since = None

        while time.time() < deadline:
            current = self._latest_response_text()
            if current and current == last_text:
                if stable_since is None:
                    stable_since = time.time()
                elif time.time() - stable_since >= settings.copilot_stable_seconds:
                    log.info("Response stabilized (%d chars).", len(current))
                    return current
            else:
                stable_since = None
                last_text = current
            time.sleep(1)

        if last_text:
            log.warning("Timed out but returning last captured response.")
            return last_text
        raise SummarizerError("Timed out waiting for a Copilot response.")

    def _latest_response_text(self) -> str:
        try:
            elements = self._driver.find_elements(By.CSS_SELECTOR, settings.copilot_response_selector)
        except WebDriverException:
            return ""
        if not elements:
            return ""
        return (elements[-1].text or "").strip()

    # ---------- diagnostics ----------
    def _screenshot(self, label: str) -> None:
        try:
            settings.screenshot_dir.mkdir(parents=True, exist_ok=True)
            path = settings.screenshot_dir / f"{label}_{int(time.time())}.png"
            self._driver.save_screenshot(str(path))
            log.info("Saved debug screenshot: %s", path)
        except Exception:
            pass
