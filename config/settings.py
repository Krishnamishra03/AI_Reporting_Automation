"""
Central configuration.

All settings are read from environment variables (loaded from a local .env file
via python-dotenv). This keeps secrets out of the source code and makes it easy
to switch between development and production without changing any code.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

# Load .env located at the project root (one level above this /config folder).
PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


def _get(key: str, default: str = "") -> str:
    return os.getenv(key, default).strip()


def _get_bool(key: str, default: bool = False) -> bool:
    val = os.getenv(key)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def _get_int(key: str, default: int) -> int:
    try:
        return int(os.getenv(key, str(default)))
    except (TypeError, ValueError):
        return default


def _resolve(path_str: str) -> Path:
    """Resolve a (possibly relative) path against the project root."""
    p = Path(path_str)
    return p if p.is_absolute() else (PROJECT_ROOT / p)


def _get_list(key: str) -> list[str]:
    raw = _get(key)
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass
class Settings:
    # Folders
    pdf_input_dir: Path = field(default_factory=lambda: _resolve(_get("PDF_INPUT_DIR", "./data/input")))
    pdf_archive_dir: Path = field(default_factory=lambda: _resolve(_get("PDF_ARCHIVE_DIR", "./data/archive")))
    screenshot_dir: Path = field(default_factory=lambda: _resolve(_get("SCREENSHOT_DIR", "./logs/screenshots")))

    # Database
    database_url: str = field(default_factory=lambda: _get("DATABASE_URL", "sqlite:///./data/automation.db"))

    # Browser / Copilot
    browser: str = field(default_factory=lambda: _get("BROWSER", "edge").lower())
    browser_user_data_dir: Path = field(
        default_factory=lambda: _resolve(_get("BROWSER_USER_DATA_DIR", "./data/browser_profile"))
    )
    browser_headless: bool = field(default_factory=lambda: _get_bool("BROWSER_HEADLESS", False))
    copilot_url: str = field(default_factory=lambda: _get("COPILOT_URL", "https://m365.cloud.microsoft/chat"))
    copilot_response_timeout: int = field(default_factory=lambda: _get_int("COPILOT_RESPONSE_TIMEOUT", 180))
    copilot_stable_seconds: int = field(default_factory=lambda: _get_int("COPILOT_STABLE_SECONDS", 6))

    copilot_file_input_selector: str = field(
        default_factory=lambda: _get("COPILOT_FILE_INPUT_SELECTOR", 'input[type="file"]')
    )
    copilot_attach_button_selector: str = field(
        default_factory=lambda: _get("COPILOT_ATTACH_BUTTON_SELECTOR", "")
    )
    copilot_prompt_selector: str = field(
        default_factory=lambda: _get("COPILOT_PROMPT_SELECTOR", 'textarea, div[contenteditable="true"]')
    )
    copilot_send_button_selector: str = field(
        default_factory=lambda: _get("COPILOT_SEND_BUTTON_SELECTOR", 'button[type="submit"]')
    )
    copilot_response_selector: str = field(
        default_factory=lambda: _get(
            "COPILOT_RESPONSE_SELECTOR",
            '[data-content="ai-message"], .ai-message, [class*="assistant"]',
        )
    )

    # Email
    email_dry_run: bool = field(default_factory=lambda: _get_bool("EMAIL_DRY_RUN", True))
    smtp_host: str = field(default_factory=lambda: _get("SMTP_HOST", "smtp.office365.com"))
    smtp_port: int = field(default_factory=lambda: _get_int("SMTP_PORT", 587))
    smtp_use_tls: bool = field(default_factory=lambda: _get_bool("SMTP_USE_TLS", True))
    smtp_username: str = field(default_factory=lambda: _get("SMTP_USERNAME", ""))
    smtp_password: str = field(default_factory=lambda: _get("SMTP_PASSWORD", ""))
    email_from: str = field(default_factory=lambda: _get("EMAIL_FROM", ""))
    email_to: list[str] = field(default_factory=lambda: _get_list("EMAIL_TO"))
    email_cc: list[str] = field(default_factory=lambda: _get_list("EMAIL_CC"))
    email_subject_prefix: str = field(default_factory=lambda: _get("EMAIL_SUBJECT_PREFIX", "[Report Summary]"))

    # Prompt template file
    prompt_template_path: Path = field(default_factory=lambda: PROJECT_ROOT / "config" / "prompt_template.txt")

    def ensure_dirs(self) -> None:
        """Create all runtime folders if they do not exist yet."""
        for d in (self.pdf_input_dir, self.pdf_archive_dir, self.screenshot_dir):
            d.mkdir(parents=True, exist_ok=True)
        # SQLite file's parent folder
        if self.database_url.startswith("sqlite"):
            db_path = self.database_url.split("///", 1)[-1]
            _resolve(db_path).parent.mkdir(parents=True, exist_ok=True)

    def load_prompt(self) -> str:
        return self.prompt_template_path.read_text(encoding="utf-8")


# Singleton-style settings object imported everywhere.
settings = Settings()
