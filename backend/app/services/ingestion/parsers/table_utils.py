"""Shared table normalization helpers.

Produces clean, financially-aware ``ParsedTable`` objects so downstream
consumers (financial-analysis) receive consistent, coercible numeric cells.

All helpers are defensive: malformed input is returned untouched rather than
raising. Numeric coercion normalizes common accounting/finance notations:
currency symbols, thousands separators, percentages, parenthesized negatives
and magnitude suffixes (K/M/B/T).
"""

from __future__ import annotations

import re
from typing import Optional

from ....models.document import ParsedTable

# Recognized currency symbols (kept broad but bounded).
_CURRENCY = "$€£¥₹"
_CURRENCY_RE = re.compile(rf"[{_CURRENCY}]")

# Magnitude suffixes -> multiplier. Applied only to otherwise-numeric strings.
_MAGNITUDE = {
    "k": 1_000,
    "m": 1_000_000,
    "b": 1_000_000_000,
    "bn": 1_000_000_000,
    "t": 1_000_000_000_000,
}

# A token that (after stripping currency/commas/spaces) looks like a number,
# optionally with a trailing magnitude/percent marker.
_NUMERIC_BODY_RE = re.compile(
    r"^[+-]?\d{1,3}(?:,\d{3})*(?:\.\d+)?$|^[+-]?\d*\.?\d+$"
)


def clean_text(value: object) -> str:
    """Coerce any cell value to a trimmed, single-spaced string."""
    if value is None:
        return ""
    text = str(value).replace("\r", " ").replace("\n", " ")
    return re.sub(r"\s+", " ", text).strip()


def is_numeric_like(value: object) -> bool:
    """True if the value parses as a finance/accounting number."""
    return coerce_number(value) is not None


def coerce_number(value: object) -> Optional[float]:
    """Parse a finance/accounting-formatted cell into a float.

    Handles ``$1,234.56``, ``(1,200)`` (negative), ``45%``, ``1.2M``, ``£3bn``.
    Returns ``None`` when the value is not numeric (leaves callers free to keep
    the original string).
    """
    text = clean_text(value)
    if not text:
        return None

    negative = False
    # Parenthesized negatives: (1,234) -> -1234
    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1].strip()

    is_percent = text.endswith("%")
    if is_percent:
        text = text[:-1].strip()

    # Strip currency symbols and any surrounding whitespace.
    text = _CURRENCY_RE.sub("", text).strip()

    # Detect and split a trailing magnitude suffix (case-insensitive).
    multiplier = 1
    suffix_match = re.search(r"([a-zA-Z]{1,2})$", text)
    if suffix_match:
        suffix = suffix_match.group(1).lower()
        if suffix in _MAGNITUDE:
            multiplier = _MAGNITUDE[suffix]
            text = text[: suffix_match.start()].strip()

    if not _NUMERIC_BODY_RE.match(text):
        return None

    try:
        number = float(text.replace(",", ""))
    except (ValueError, TypeError):
        return None

    number *= multiplier
    if negative:
        number = -number
    if is_percent:
        number = number / 100.0
    return number


def normalize_number(value: object) -> str:
    """Return a canonical numeric string when possible, else cleaned text.

    Integers render without a trailing ``.0``; non-numeric cells are returned
    as trimmed text so no information is lost.
    """
    number = coerce_number(value)
    if number is None:
        return clean_text(value)
    if number == int(number):
        return str(int(number))
    return repr(number)


def normalize_headers(headers: list[object]) -> list[str]:
    """Clean headers, filling blanks with positional ``column_N`` names."""
    cleaned: list[str] = []
    for idx, header in enumerate(headers):
        name = clean_text(header)
        cleaned.append(name if name else f"column_{idx + 1}")
    return cleaned


def _escape_md(cell: str) -> str:
    return cell.replace("|", "\\|")


def to_markdown(headers: list[str], rows: list[list[str]]) -> str:
    """Render headers + rows as a GitHub-flavored Markdown table."""
    if not headers and rows:
        width = max((len(r) for r in rows), default=0)
        headers = [f"column_{i + 1}" for i in range(width)]
    if not headers:
        return ""

    width = len(headers)
    lines = [
        "| " + " | ".join(_escape_md(h) for h in headers) + " |",
        "| " + " | ".join(["---"] * width) + " |",
    ]
    for row in rows:
        padded = [clean_text(c) for c in row[:width]]
        padded += [""] * (width - len(padded))
        lines.append("| " + " | ".join(_escape_md(c) for c in padded) + " |")
    return "\n".join(lines)


def make_table(
    headers: list[object],
    rows: list[list[object]],
    *,
    caption: Optional[str] = None,
    page: Optional[int] = None,
    normalize_numbers: bool = True,
) -> ParsedTable:
    """Build a normalized ``ParsedTable`` with a Markdown rendering.

    Cleans headers, trims every cell and (optionally) canonicalizes numeric
    cells so financial parsing downstream is deterministic.
    """
    clean_headers = normalize_headers(list(headers))
    clean_rows: list[list[str]] = []
    for row in rows:
        if normalize_numbers:
            clean_rows.append([normalize_number(cell) for cell in row])
        else:
            clean_rows.append([clean_text(cell) for cell in row])

    markdown = to_markdown(clean_headers, clean_rows)
    return ParsedTable(
        caption=clean_text(caption) or None,
        headers=clean_headers,
        rows=clean_rows,
        page=page,
        markdown=markdown or None,
    )


def rows_are_empty(rows: list[list[object]]) -> bool:
    """True when every cell across all rows is blank."""
    return all(not clean_text(cell) for row in rows for cell in row)
