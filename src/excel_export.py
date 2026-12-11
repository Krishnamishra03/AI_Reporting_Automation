"""
Write a Copilot answer into an Excel (.xlsx) file in a NEW timestamped folder.

If the answer contains the structured JSON we asked for, we lay it out nicely
(overview + separate rows for each key point / risk / recommendation / figure).
Otherwise we still save the full raw answer so nothing is lost.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from config.settings import settings
from src.summarizer.schema import parse_summary

log = logging.getLogger(__name__)

OUTPUT_ROOT = settings.pdf_input_dir.parent / "output"  # data/output

_HEADER_FILL = PatternFill("solid", fgColor="2563EB")
_HEADER_FONT = Font(bold=True, color="FFFFFF")
_SECTION_FONT = Font(bold=True, size=12, color="1F2937")
_WRAP = Alignment(wrap_text=True, vertical="top")


def _new_output_dir(pdf_name: str) -> Path:
    stem = Path(pdf_name).stem[:40]
    folder = OUTPUT_ROOT / f"{time.strftime('%Y%m%d_%H%M%S')}_{stem}"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _autosize(ws, max_width: int = 80) -> None:
    for col in ws.columns:
        length = 0
        letter = get_column_letter(col[0].column)
        for cell in col:
            if cell.value is not None:
                length = max(length, min(max_width, max(len(str(cell.value)), 10)))
        ws.column_dimensions[letter].width = min(max_width, length + 2)


def export_answer_to_excel(answer_text: str, pdf_name: str) -> Path:
    """Build the .xlsx and return its full path."""
    folder = _new_output_dir(pdf_name)
    xlsx_path = folder / "summary.xlsx"

    summary, _json = parse_summary(answer_text)

    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"

    def header_row(a: str, b: str) -> None:
        ws.append([a, b])
        for cell in ws[ws.max_row]:
            cell.fill = _HEADER_FILL
            cell.font = _HEADER_FONT

    if summary is not None:
        header_row("Field", "Value")
        ws.append(["Title", summary.title])
        ws.append(["Report date", summary.report_date])
        ws.append(["Executive overview", summary.executive_overview])

        def section(title: str, items: list[str]) -> None:
            ws.append([])
            ws.append([title])
            ws[ws.max_row][0].font = _SECTION_FONT
            if items:
                for idx, it in enumerate(items, start=1):
                    ws.append([idx, it])
            else:
                ws.append(["-", "(none)"])

        section("Key points", summary.key_points)
        section("Risks", summary.risks)
        section("Recommendations", summary.recommendations)
        section("Financial highlights", summary.financial_highlights)
    else:
        # No clean JSON - dump the raw answer so the user still gets the content.
        header_row("Copilot answer", "")
        for line in answer_text.splitlines() or [answer_text]:
            ws.append([line])

    # Wrap the value column and widen columns.
    for row in ws.iter_rows():
        for cell in row:
            cell.alignment = _WRAP
    _autosize(ws)
    ws.column_dimensions["B"].width = 90

    # Second sheet: the full raw answer, always.
    raw = wb.create_sheet("Raw answer")
    raw["A1"] = "Full Copilot response"
    raw["A1"].font = _HEADER_FONT
    raw["A1"].fill = _HEADER_FILL
    raw["A2"] = answer_text
    raw["A2"].alignment = _WRAP
    raw.column_dimensions["A"].width = 120

    wb.save(str(xlsx_path))
    log.info("Wrote Excel: %s", xlsx_path)
    return xlsx_path
