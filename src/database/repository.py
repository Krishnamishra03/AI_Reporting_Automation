"""
Repository layer: all database reads/writes go through these helper functions,
so the rest of the app never touches SQLAlchemy sessions directly.
"""

from __future__ import annotations

from typing import Optional

from src.database.db import session_scope
from src.database.models import EmailLog, ErrorLog, PdfDocument, Summary


def get_document_by_hash(sha256: str) -> Optional[PdfDocument]:
    with session_scope() as s:
        doc = s.query(PdfDocument).filter_by(sha256=sha256).one_or_none()
        if doc:
            s.expunge(doc)  # detach so it is usable outside the session
        return doc


def create_document(file_name: str, sha256: str, status: str = "pending") -> int:
    with session_scope() as s:
        doc = PdfDocument(file_name=file_name, sha256=sha256, status=status)
        s.add(doc)
        s.flush()
        return doc.id


def set_document_status(document_id: int, status: str, archived_path: str = "") -> None:
    with session_scope() as s:
        doc = s.get(PdfDocument, document_id)
        if doc:
            doc.status = status
            if archived_path:
                doc.archived_path = archived_path


def add_summary(document_id: int, raw_response: str, parsed_json: str, is_valid: bool) -> int:
    with session_scope() as s:
        summary = Summary(
            document_id=document_id,
            raw_response=raw_response,
            parsed_json=parsed_json,
            is_valid=is_valid,
        )
        s.add(summary)
        s.flush()
        return summary.id


def add_email_log(document_id: int, recipients: str, subject: str, status: str, error: str = "") -> int:
    with session_scope() as s:
        log = EmailLog(
            document_id=document_id,
            recipients=recipients,
            subject=subject,
            status=status,
            error=error,
        )
        s.add(log)
        s.flush()
        return log.id


def add_error_log(stage: str, message: str, traceback: str = "", pdf_hash: str = "") -> None:
    with session_scope() as s:
        s.add(ErrorLog(stage=stage, message=message, traceback=traceback, pdf_hash=pdf_hash))
