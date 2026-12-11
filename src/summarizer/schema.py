"""
Pydantic model describing the structured summary we ask Copilot to return,
plus a tolerant parser that extracts JSON even if the model wraps it in text
or code fences.
"""

from __future__ import annotations

import json
import re
from typing import Optional

from pydantic import BaseModel, Field


class ExecutiveSummary(BaseModel):
    title: str = ""
    report_date: str = ""
    executive_overview: str = ""
    key_points: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    financial_highlights: list[str] = Field(default_factory=list)


def _extract_json_blob(text: str) -> Optional[str]:
    """Return the first {...} JSON object found in the text, if any."""
    # Strip common ```json ... ``` fences first.
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fenced:
        return fenced.group(1)
    # Otherwise grab from the first "{" to the last "}".
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    return None


def parse_summary(raw_response: str) -> tuple[Optional[ExecutiveSummary], str]:
    """
    Try to parse the raw Copilot response into an ExecutiveSummary.

    Returns (summary_or_None, parsed_json_string). If parsing fails, the model
    is None and the JSON string is empty - the raw text is still stored so no
    information is lost.
    """
    blob = _extract_json_blob(raw_response)
    if not blob:
        return None, ""
    try:
        data = json.loads(blob)
        summary = ExecutiveSummary.model_validate(data)
        return summary, summary.model_dump_json()
    except (json.JSONDecodeError, ValueError):
        return None, ""
