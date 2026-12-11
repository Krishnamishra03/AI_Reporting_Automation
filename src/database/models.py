"""
SQLAlchemy ORM models.

Four tables cover the whole pipeline:

- PdfDocument : one row per PDF, with its SHA-256 hash to prevent duplicates.
- Summary     : the AI-generated summary (raw text + parsed JSON) for a PDF.
- EmailLog    : record of each email send attempt.
- ErrorLog    : any failure, tagged with the stage where it happened.

The models are database-agnostic, so moving from SQLite to SQL Server later
only requires changing DATABASE_URL in .env (plus installing an ODBC driver).
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class PdfDocument(Base):
    __tablename__ = "pdf_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    file_name: Mapped[str] = mapped_column(String(512))
    sha256: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    # pending | processing | summarized | emailed | failed | duplicate
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True)
    archived_path: Mapped[str] = mapped_column(String(1024), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)

    summaries: Mapped[list["Summary"]] = relationship(back_populates="document", cascade="all, delete-orphan")
    emails: Mapped[list["EmailLog"]] = relationship(back_populates="document", cascade="all, delete-orphan")


class Summary(Base):
    __tablename__ = "summaries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("pdf_documents.id"), index=True)
    raw_response: Mapped[str] = mapped_column(Text)
    # The JSON string after parsing/validation (empty if parsing failed).
    parsed_json: Mapped[str] = mapped_column(Text, default="")
    is_valid: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    document: Mapped["PdfDocument"] = relationship(back_populates="summaries")


class EmailLog(Base):
    __tablename__ = "email_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("pdf_documents.id"), index=True)
    recipients: Mapped[str] = mapped_column(String(2048))
    subject: Mapped[str] = mapped_column(String(1024))
    # sent | dry_run | failed
    status: Mapped[str] = mapped_column(String(32))
    error: Mapped[str] = mapped_column(Text, default="")
    sent_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    document: Mapped["PdfDocument"] = relationship(back_populates="emails")


class ErrorLog(Base):
    __tablename__ = "error_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pdf_hash: Mapped[str] = mapped_column(String(64), default="", index=True)
    stage: Mapped[str] = mapped_column(String(64))
    message: Mapped[str] = mapped_column(Text)
    traceback: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
