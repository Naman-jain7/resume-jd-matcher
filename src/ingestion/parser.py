"""Deterministic layout indicators for extracted PDF and DOCX text."""
from __future__ import annotations

import re
from typing import Any, Dict

from schemas.parse_resume import StructuralMetadata


# ---------------------------------------------------------------------------
# Heuristic pre-analysis helpers
# ---------------------------------------------------------------------------


def _detect_layout_type(text: str) -> str:
    """
    Coarse heuristic: infer the visual layout architecture from text markers.

    - "two-column"  → pdfplumber tends to place two independent column streams
                      side-by-side; we detect short lines interleaved with
                      longer ones, or explicit '|' separators from table render.
    - "grid"        → multiple markdown table blocks detected.
    - "single-column" → default fallback.
    """

    lines = [l for l in text.splitlines() if l.strip()]

    if not lines:
        return "single-column"

    # Grid: several markdown table rows
    table_lines = [l for l in lines if l.startswith("|") and "|" in l[1:]]
    if len(table_lines) >= 6:
        return "grid"

    # Two-column heuristic: high proportion of very short lines (< 40 chars)
    #   suggests two streams were extracted alternately.
    short = sum(1 for l in lines if len(l.strip()) < 40)
    if short / len(lines) > 0.55 and len(lines) > 20:
        return "two-column"

    return "single-column"


def _has_tables(text: str) -> bool:
    """True if the text contains at least one markdown table (from the loader)."""
    table_rows = [l for l in text.splitlines() if l.startswith("|") and "|" in l[1:]]
    return len(table_rows) >= 3  # header + divider + at least one data row


def _has_bullet_points(text: str) -> bool:
    """True if the text contains common bullet-point markers."""
    bullet_pattern = re.compile(r"^\s*[-•*▪▸◦–]\s+\S", re.MULTILINE)
    return bool(bullet_pattern.search(text))


def _pre_analyse(text: str) -> Dict[str, Any]:
    """Return a lightweight metadata dict for report display."""
    return {
        "layout_type": _detect_layout_type(text),
        "has_tables": _has_tables(text),
        "has_bullet_points": _has_bullet_points(text),
    }


# ---------------------------------------------------------------------------
# Public parser entry point
# ---------------------------------------------------------------------------


def parse_resume(extracted_text: str) -> Dict[str, Any]:
    content = re.sub(r"^## Page \d+\s*$", "", extracted_text, flags=re.M)
    indicators = _pre_analyse(content)
    words = content.split()
    fragments = sum(len(w) == 1 for w in words)
    damaged = (len(words) < 3 or content.count("\ufffd") > 1 or "(cid:" in content
               or (len(words) >= 10 and fragments > 0.5 * len(words)))
    complex_layout = indicators["has_tables"] or indicators["layout_type"] != "single-column"
    return {
        "normalized_content": extracted_text,
        "structural_metadata": StructuralMetadata(
            **indicators,
            section_density="low" if len(words) < 100 else "medium" if len(words) < 600 else "high/dense",
            parsing_confidence="low" if damaged else "medium" if complex_layout else "high",
        ),
    }
