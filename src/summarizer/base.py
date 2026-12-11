"""
Summarizer interface.

Any summarization backend (Copilot via Selenium now, Azure OpenAI / Graph later)
implements this one method. The rest of the pipeline depends ONLY on this
interface, so swapping backends never touches the orchestrator.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path


class SummarizerError(Exception):
    """Raised when a summarizer cannot produce a result."""


class Summarizer(ABC):
    @abstractmethod
    def summarize(self, pdf_path: Path, prompt: str) -> str:
        """Upload the PDF, send the prompt, and return the raw response text."""
        raise NotImplementedError

    def close(self) -> None:
        """Release any resources (browser, connections). Safe to override."""

    def __enter__(self) -> "Summarizer":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()
