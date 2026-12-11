"""
Orchestrator: runs the full pipeline for every pending PDF.

Flow per PDF:
    discover -> fully-copied check -> hash -> duplicate check -> validate
    -> Copilot summary (Selenium) -> parse -> store in DB
    -> build & send email (dry-run by default) -> archive PDF

Run it with:
    python -m src.main

The browser is opened ONCE and reused for all PDFs in the batch (faster and
keeps your Copilot session warm).
"""

from __future__ import annotations

import logging
import traceback
from pathlib import Path

from config.settings import settings
from src.common.logging_config import setup_logging
from src.database import repository as repo
from src.database.db import init_db
from src.email_sender.sender import send_summary_email
from src.pdf_source import (
    archive_pdf,
    is_fully_copied,
    list_pending_pdfs,
    sha256_of,
    validate_pdf,
)
from src.summarizer.base import Summarizer, SummarizerError
from src.summarizer.copilot_selenium import CopilotSeleniumSummarizer
from src.summarizer.schema import parse_summary

log = logging.getLogger(__name__)


def process_one(pdf_path: Path, summarizer: Summarizer, prompt: str) -> None:
    file_name = pdf_path.name

    if not is_fully_copied(pdf_path):
        log.info("Skipping %s - still being copied.", file_name)
        return

    file_hash = sha256_of(pdf_path)

    # Duplicate check
    existing = repo.get_document_by_hash(file_hash)
    if existing and existing.status in {"summarized", "emailed"}:
        log.info("Duplicate already processed (%s). Archiving.", file_name)
        archive_pdf(pdf_path)
        return

    # Validate
    v = validate_pdf(pdf_path)
    if not v.ok:
        log.error("Invalid PDF %s: %s", file_name, v.reason)
        repo.add_error_log("validation", v.reason, pdf_hash=file_hash)
        if not existing:
            repo.create_document(file_name, file_hash, status="failed")
        return

    doc_id = existing.id if existing else repo.create_document(file_name, file_hash, status="processing")
    repo.set_document_status(doc_id, "processing")

    # ---- Summarize via Copilot ----
    try:
        raw = summarizer.summarize(pdf_path, prompt)
    except SummarizerError as exc:
        log.error("Summarization failed for %s: %s", file_name, exc)
        repo.add_error_log("summarize", str(exc), traceback.format_exc(), pdf_hash=file_hash)
        repo.set_document_status(doc_id, "failed")
        return

    summary, parsed_json = parse_summary(raw)
    repo.add_summary(doc_id, raw_response=raw, parsed_json=parsed_json, is_valid=summary is not None)
    repo.set_document_status(doc_id, "summarized")
    if summary is None:
        log.warning("Could not parse structured JSON for %s; raw text stored and will be emailed.", file_name)

    # ---- Email ----
    result = send_summary_email(summary, raw, source_file=file_name)
    repo.add_email_log(doc_id, result.recipients, result.subject, result.status, result.error)
    if result.status == "failed":
        log.error("Email failed for %s: %s", file_name, result.error)
        repo.add_error_log("email", result.error, pdf_hash=file_hash)
        # Keep the PDF (do not archive) so a retry is possible.
        return
    if result.status == "sent":
        repo.set_document_status(doc_id, "emailed")

    # ---- Archive ----
    archived = archive_pdf(pdf_path)
    repo.set_document_status(doc_id, repo_status(result.status), archived_path=str(archived))


def repo_status(email_status: str) -> str:
    return "emailed" if email_status == "sent" else "summarized"


def run() -> None:
    setup_logging()
    settings.ensure_dirs()
    init_db()
    prompt = settings.load_prompt()

    pending = list_pending_pdfs()
    if not pending:
        log.info("No PDFs found in %s", settings.pdf_input_dir)
        return

    log.info("Found %d PDF(s) to process.", len(pending))

    # Open the browser once for the whole batch.
    summarizer = CopilotSeleniumSummarizer()
    try:
        for pdf_path in pending:
            log.info("=" * 60)
            log.info("Processing: %s", pdf_path.name)
            try:
                process_one(pdf_path, summarizer, prompt)
            except Exception as exc:  # noqa: BLE001 - never let one PDF kill the batch
                log.exception("Unexpected error on %s", pdf_path.name)
                repo.add_error_log("pipeline", str(exc), traceback.format_exc())
    finally:
        summarizer.close()
        log.info("Done.")


if __name__ == "__main__":
    run()
