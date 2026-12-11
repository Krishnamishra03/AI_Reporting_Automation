"""
End-to-end probe: open Copilot, attach the sample PDF, type a prompt, SEND,
then find & print the response container selector + text.

Uses the hardened CopilotSeleniumSummarizer steps so we verify the real flow.
Saves logs/capture_report.json and screenshots.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from selenium.webdriver.common.by import By

from config.settings import settings
from src.summarizer.copilot_selenium import CopilotSeleniumSummarizer

PDF = settings.pdf_input_dir / "sample_q3_report.pdf"
PROMPT = "Is PDF report ko padho aur ek short executive summary 5 bullet points me do."
# Known facts from the sample PDF - used to locate the answer bubble.
TOKENS = ("ACME", "48.2", "APAC", "4.3", "1,240", "revenue", "churn")

CANDIDATES = [
    '[data-content="ai-message"]',
    '[data-testid*="assistant" i]',
    '[class*="assistant" i]',
    '[class*="message" i]',
    '[role="article"]',
    "article",
]


def main():
    settings.screenshot_dir.mkdir(parents=True, exist_ok=True)
    report = {}
    summ = CopilotSeleniumSummarizer()
    d = summ._driver
    try:
        summ._open_copilot()
        summ._upload_pdf(PDF)
        report["upload"] = "ok"
        summ._type_prompt(PROMPT)
        report["prompt"] = "ok"
        sent = summ._click_send()
        report["sent"] = sent
        d.save_screenshot(str(settings.screenshot_dir / "capture_after_send.png"))

        # Wait up to 120s for an answer bubble that contains our known tokens.
        found = None
        deadline = time.time() + 120
        while time.time() < deadline and not found:
            for sel in CANDIDATES:
                try:
                    els = d.find_elements(By.CSS_SELECTOR, sel)
                except Exception:
                    continue
                for el in els:
                    txt = (el.text or "").strip()
                    if len(txt) > 40 and any(t.lower() in txt.lower() for t in TOKENS):
                        found = {"selector": sel, "text_len": len(txt), "text": txt[:1500]}
                        break
                if found:
                    break
            if not found:
                time.sleep(3)

        report["answer"] = found
        d.save_screenshot(str(settings.screenshot_dir / "capture_answer.png"))

        if not found:
            # Dump the biggest text blocks so we can pick a selector manually.
            blocks = []
            for el in d.find_elements(By.CSS_SELECTOR, "div, article, section"):
                try:
                    t = (el.text or "").strip()
                    if len(t) > 120:
                        blocks.append({
                            "tag": el.tag_name,
                            "class": (el.get_attribute("class") or "")[:80],
                            "data_content": el.get_attribute("data-content"),
                            "data_testid": el.get_attribute("data-testid"),
                            "len": len(t),
                            "head": t[:120],
                        })
                except Exception:
                    pass
            blocks.sort(key=lambda b: b["len"])
            report["text_blocks"] = blocks[:12]

        Path(settings.screenshot_dir.parent / "capture_report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(json.dumps(report, indent=2, ensure_ascii=False)[:4000])
    finally:
        # keep the browser a moment, then close so the profile frees up
        time.sleep(2)
        summ.close()


if __name__ == "__main__":
    main()
