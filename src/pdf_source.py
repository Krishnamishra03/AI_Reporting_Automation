"""
PDF discovery, validation, hashing and archiving.

Responsibilities:
  - List PDFs waiting in the input folder.
  - Skip files that are still being copied (size keeps changing).
  - Compute a SHA-256 hash for duplicate detection.
  - Validate that the PDF is readable and not encrypted (via PyMuPDF).
  - Move a processed PDF into the archive folder.
"""

from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import dataclass
from pathlib import Path

import fitz  # PyMuPDF

from config.settings import settings

log = logging.getLogger(__name__)


@dataclass
class PdfValidation:
    ok: bool
    reason: str = ""


def list_pending_pdfs() -> list[Path]:
    """Return PDFs in the input folder, sorted oldest first."""
    pdfs = sorted(
        settings.pdf_input_dir.glob("*.pdf"),
        key=lambda p: p.stat().st_mtime,
    )
    return pdfs


def is_fully_copied(path: Path, checks: int = 3, interval: float = 1.0) -> bool:
    """
    Return True once the file size is stable across a few checks, meaning the
    copy into the folder has finished.
    """
    try:
        last = -1
        for _ in range(checks):
            size = path.stat().st_size
            if size != last:
                last = size
                time.sleep(interval)
            else:
                return True
        # One final confirm
        return path.stat().st_size == last
    except OSError:
        return False


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def validate_pdf(path: Path) -> PdfValidation:
    """Check the PDF opens, is not encrypted, and has at least one page."""
    try:
        with fitz.open(path) as doc:
            if doc.needs_pass:
                return PdfValidation(False, "PDF is password-protected/encrypted.")
            if doc.page_count < 1:
                return PdfValidation(False, "PDF has no pages.")
            # Touch the first page to ensure it is not corrupt.
            _ = doc.load_page(0)
        return PdfValidation(True)
    except Exception as exc:  # noqa: BLE001
        return PdfValidation(False, f"Unreadable/corrupt PDF: {exc}")


def extract_text(path: Path) -> str:
    """
    Extract ALL text from the PDF, every page, in reading order.

    Pages are separated by a marker so Copilot can tell them apart. This is the
    text we paste into the prompt (instead of attaching the file), which lets a
    free Copilot account answer - attachments are blocked on the free tier.
    """
    parts: list[str] = []
    with fitz.open(path) as doc:
        for i, page in enumerate(doc, start=1):
            text = page.get_text("text") or ""
            parts.append(f"----- Page {i} -----\n{text.strip()}")
    return "\n\n".join(parts).strip()


def archive_pdf(path: Path) -> Path:
    """Move the PDF into the archive folder; returns the new path."""
    settings.pdf_archive_dir.mkdir(parents=True, exist_ok=True)
    target = settings.pdf_archive_dir / path.name
    # Avoid overwriting an existing archived file of the same name.
    if target.exists():
        stem, suffix = target.stem, target.suffix
        target = settings.pdf_archive_dir / f"{stem}_{int(time.time())}{suffix}"
    path.replace(target)
    log.info("Archived %s -> %s", path.name, target)
    return target
