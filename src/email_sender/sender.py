"""
Email sender (SMTP + Jinja2 HTML template).

SAFETY: Controlled by EMAIL_DRY_RUN in .env. When dry run is ON (the default),
the email is fully built and logged but NOT actually sent - so you can verify
the content and recipients before any real message goes to executives. Flip
EMAIL_DRY_RUN=false only when you are ready to send for real.
"""

from __future__ import annotations

import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from typing import Optional

from jinja2 import Environment, FileSystemLoader, select_autoescape

from config.settings import settings
from src.summarizer.schema import ExecutiveSummary

log = logging.getLogger(__name__)

_TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"
_env = Environment(
    loader=FileSystemLoader(str(_TEMPLATE_DIR)),
    autoescape=select_autoescape(["html", "xml"]),
)


def build_html(summary: Optional[ExecutiveSummary], raw_response: str, source_file: str) -> str:
    template = _env.get_template("executive_summary.html")
    ctx = {
        "parsed": summary is not None,
        "raw_response": raw_response,
        "source_file": source_file,
        "title": "",
        "report_date": "",
        "executive_overview": "",
        "key_points": [],
        "risks": [],
        "recommendations": [],
        "financial_highlights": [],
    }
    if summary is not None:
        ctx.update(summary.model_dump())
    return template.render(**ctx)


def build_subject(summary: Optional[ExecutiveSummary], source_file: str) -> str:
    title = (summary.title if summary and summary.title else source_file)
    return f"{settings.email_subject_prefix} {title}".strip()


class EmailResult:
    def __init__(self, status: str, recipients: str, subject: str, error: str = ""):
        self.status = status  # sent | dry_run | failed
        self.recipients = recipients
        self.subject = subject
        self.error = error


def send_summary_email(
    summary: Optional[ExecutiveSummary],
    raw_response: str,
    source_file: str,
) -> EmailResult:
    recipients = list(settings.email_to)
    cc = list(settings.email_cc)
    all_recipients = recipients + cc
    recipients_str = ", ".join(all_recipients)
    subject = build_subject(summary, source_file)
    html = build_html(summary, raw_response, source_file)

    if not recipients:
        return EmailResult("failed", "", subject, error="No recipients configured (EMAIL_TO is empty).")

    if settings.email_dry_run:
        log.warning("EMAIL_DRY_RUN is ON - not sending. Would email: %s | subject: %s", recipients_str, subject)
        return EmailResult("dry_run", recipients_str, subject)

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = settings.email_from
    msg["To"] = ", ".join(recipients)
    if cc:
        msg["Cc"] = ", ".join(cc)
    msg.attach(MIMEText("Please view this summary in an HTML-capable email client.", "plain"))
    msg.attach(MIMEText(html, "html"))

    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=30) as server:
            if settings.smtp_use_tls:
                server.starttls()
            if settings.smtp_username:
                server.login(settings.smtp_username, settings.smtp_password)
            server.sendmail(settings.email_from, all_recipients, msg.as_string())
        log.info("Email sent to %s", recipients_str)
        return EmailResult("sent", recipients_str, subject)
    except Exception as exc:  # noqa: BLE001 - we want to record any send failure
        log.error("Email send failed: %s", exc)
        return EmailResult("failed", recipients_str, subject, error=str(exc))
