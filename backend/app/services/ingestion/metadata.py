"""Metadata extraction for ingested documents.

Two-phase design:

* :meth:`MetadataExtractor.base_metadata` runs *before* parsing. It only needs
  the raw bytes and filename to decide the physical ``SourceFormat`` (extension
  first, magic-byte sniffing as a correction) and to compute the content hash
  used for dedup. This metadata object is handed to the parser.
* :meth:`MetadataExtractor.enrich` runs *after* parsing. With the parsed text
  and structural elements available it classifies the :class:`DocumentType`,
  detects a title and a primary date, and counts pages/slides.

All heuristics are pure Python (no NLP dependencies) and never raise on bad
input -- callers wrap them but every method is defensively coded regardless.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from typing import Optional

from ...models.document import (
    DocumentMetadata,
    DocumentType,
    ParsedDocument,
    SourceFormat,
)

# --- Format detection -------------------------------------------------------

_EXT_FORMAT: dict[str, SourceFormat] = {
    "pdf": SourceFormat.pdf,
    "pptx": SourceFormat.pptx,
    "ppt": SourceFormat.pptx,
    "docx": SourceFormat.docx,
    "doc": SourceFormat.docx,
    "xlsx": SourceFormat.xlsx,
    "xls": SourceFormat.xlsx,
    "xlsm": SourceFormat.xlsx,
    "csv": SourceFormat.csv,
    "tsv": SourceFormat.csv,
    "md": SourceFormat.markdown,
    "markdown": SourceFormat.markdown,
    "txt": SourceFormat.txt,
    "text": SourceFormat.txt,
    "png": SourceFormat.image,
    "jpg": SourceFormat.image,
    "jpeg": SourceFormat.image,
    "gif": SourceFormat.image,
    "tif": SourceFormat.image,
    "tiff": SourceFormat.image,
    "bmp": SourceFormat.image,
    "webp": SourceFormat.image,
}


def _extension(filename: str) -> str:
    _, _, ext = filename.rpartition(".")
    return ext.lower() if ext and ext != filename else ""


def _sniff_magic(content: bytes) -> Optional[SourceFormat]:
    """Return a format from magic bytes, or None when ambiguous/unknown.

    OOXML files (pptx/docx/xlsx) all share the ZIP signature so magic alone
    cannot distinguish them -- we only use magic to correct clearly wrong
    extensions (e.g. a PDF renamed to ``.dat``).
    """
    if not content:
        return None
    head = content[:16]
    if head.startswith(b"%PDF"):
        return SourceFormat.pdf
    if head.startswith(b"\x89PNG") or head[:3] == b"\xff\xd8\xff" or head[:4] in (
        b"GIF8",
        b"II*\x00",
        b"MM\x00*",
    ):
        return SourceFormat.image
    if head.startswith(b"RIFF") and content[8:12] == b"WEBP":
        return SourceFormat.image
    return None


def detect_format(filename: str, content: bytes) -> SourceFormat:
    """Detect the physical file format from extension, corrected by magic bytes."""
    ext_fmt = _EXT_FORMAT.get(_extension(filename), SourceFormat.unknown)
    magic_fmt = _sniff_magic(content)

    # Magic bytes win only when they contradict a non-OOXML extension guess or
    # when the extension told us nothing. OOXML (zip) magic is intentionally not
    # produced by _sniff_magic, so pptx/docx/xlsx keep their extension mapping.
    if magic_fmt is not None:
        if ext_fmt is SourceFormat.unknown:
            return magic_fmt
        if ext_fmt != magic_fmt and ext_fmt not in (
            SourceFormat.pptx,
            SourceFormat.docx,
            SourceFormat.xlsx,
        ):
            return magic_fmt
    return ext_fmt


def content_hash(content: bytes) -> str:
    """SHA-256 hex digest of raw bytes (exact-duplicate key)."""
    return hashlib.sha256(content).hexdigest()


# --- Document-type classification -------------------------------------------

# Keyword -> weight. Filename hits are scored higher than body hits because a
# filename is a stronger authored signal ("Q2_income_statement.xlsx").
_TYPE_KEYWORDS: dict[DocumentType, dict[str, int]] = {
    DocumentType.pitch_deck: {
        "pitch": 5, "pitch deck": 6, "investor deck": 6, "seed deck": 5,
        "series a": 3, "our mission": 2, "the ask": 3, "traction": 2,
        "go-to-market": 2, "problem": 1, "solution": 1,
    },
    DocumentType.income_statement: {
        "income statement": 6, "profit and loss": 6, "p&l": 5,
        "statement of operations": 6, "revenue": 2, "gross profit": 3,
        "operating income": 3, "net income": 3, "cost of goods sold": 3,
        "cogs": 3,
    },
    DocumentType.balance_sheet: {
        "balance sheet": 6, "total assets": 4, "total liabilities": 4,
        "shareholders equity": 4, "stockholders equity": 4,
        "current assets": 3, "accounts payable": 2, "accounts receivable": 2,
    },
    DocumentType.cash_flow: {
        "cash flow": 6, "statement of cash flows": 6,
        "operating activities": 4, "investing activities": 4,
        "financing activities": 4, "net cash": 3, "free cash flow": 3,
    },
    DocumentType.cap_table: {
        "cap table": 6, "capitalization table": 6, "fully diluted": 4,
        "preferred shares": 3, "common shares": 3, "option pool": 3,
        "ownership %": 3, "share class": 3, "liquidation preference": 3,
    },
    DocumentType.board_deck: {
        "board deck": 6, "board of directors": 4, "board meeting": 5,
        "board update": 5, "quarterly business review": 3, "qbr": 3,
        "board materials": 5,
    },
    DocumentType.customer_interview: {
        "customer interview": 6, "user interview": 6, "customer call": 5,
        "interview transcript": 5, "interviewer": 3, "interviewee": 3,
        "voice of customer": 4, "customer feedback": 3,
    },
    DocumentType.market_research: {
        "market research": 6, "market analysis": 5, "tam": 3, "sam": 2,
        "som": 2, "total addressable market": 4, "industry report": 5,
        "competitive landscape": 3, "market size": 3, "cagr": 2,
    },
    DocumentType.product_doc: {
        "product requirements": 5, "product roadmap": 5, "prd": 4,
        "product spec": 5, "feature spec": 4, "user stories": 3,
        "roadmap": 3, "product overview": 4,
    },
    DocumentType.technical_doc: {
        "architecture": 4, "technical documentation": 6, "api reference": 5,
        "system design": 4, "infrastructure": 3, "data model": 3,
        "engineering": 2, "deployment": 2, "microservice": 3, "schema": 2,
    },
    DocumentType.commercial_agreement: {
        "master services agreement": 6, "msa": 4, "statement of work": 5,
        "sow": 4, "purchase order": 4, "commercial agreement": 6,
        "order form": 4, "subscription agreement": 5, "reseller": 3,
    },
    DocumentType.legal: {
        "agreement": 2, "confidential": 1, "terms and conditions": 4,
        "non-disclosure": 5, "nda": 4, "indemnification": 4,
        "governing law": 4, "articles of incorporation": 5, "bylaws": 4,
        "shareholder agreement": 5, "term sheet": 4, "compliance": 2,
        "warranty": 2, "liability": 2,
    },
}

# Higher threshold avoids over-eager classification into a specific type.
_TYPE_MIN_SCORE = 4


def classify_type(filename: str, text: str) -> DocumentType:
    """Score every :class:`DocumentType` against filename + body keywords."""
    fname = filename.lower()
    body = (text or "").lower()[:20000]
    scores: dict[DocumentType, int] = {}
    for dtype, keywords in _TYPE_KEYWORDS.items():
        score = 0
        for kw, weight in keywords.items():
            if kw in fname:
                score += weight * 3  # filename signal is far stronger
            if kw in body:
                score += weight
        if score:
            scores[dtype] = score
    if not scores:
        return DocumentType.other
    best = max(scores, key=lambda d: scores[d])
    return best if scores[best] >= _TYPE_MIN_SCORE else DocumentType.other


# --- Date detection ---------------------------------------------------------

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7,
    "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}

_MONTH_RE = (
    r"(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
)

_DATE_PATTERNS = [
    # 2024-03-31 / 2024/03/31
    (re.compile(r"\b(20\d{2})[-/](0?[1-9]|1[0-2])[-/](0?[1-9]|[12]\d|3[01])\b"),
     "ymd"),
    # 03/31/2024 or 3-31-24
    (re.compile(r"\b(0?[1-9]|1[0-2])[-/](0?[1-9]|[12]\d|3[01])[-/](20\d{2}|\d{2})\b"),
     "mdy"),
    # March 31, 2024  /  Mar 2024
    (re.compile(rf"\b{_MONTH_RE}\s+(?:(\d{{1,2}}),?\s+)?(20\d{{2}})\b", re.I),
     "month"),
    # Q1 2024 / FY2023
    (re.compile(r"\b(?:fy|q[1-4])\s?'?(20\d{2}|\d{2})\b", re.I), "period"),
]


def _norm_year(raw: str) -> int:
    y = int(raw)
    return y + 2000 if y < 100 else y


def detect_dates(text: str) -> list[datetime]:
    """Return all plausible dates found in ``text`` (UTC, day defaults to 1)."""
    if not text:
        return []
    found: list[datetime] = []
    sample = text[:20000]
    for pattern, kind in _DATE_PATTERNS:
        for m in pattern.finditer(sample):
            try:
                if kind == "ymd":
                    dt = datetime(int(m.group(1)), int(m.group(2)),
                                  int(m.group(3)), tzinfo=timezone.utc)
                elif kind == "mdy":
                    dt = datetime(_norm_year(m.group(3)), int(m.group(1)),
                                  int(m.group(2)), tzinfo=timezone.utc)
                elif kind == "month":
                    month = _MONTHS.get(m.group(1).lower()[:3], 1)
                    day = int(m.group(2)) if m.group(2) else 1
                    dt = datetime(int(m.group(3)), month, min(day, 28),
                                  tzinfo=timezone.utc)
                else:  # period (Q/FY) -- resolve to year only
                    dt = datetime(_norm_year(m.group(1)), 1, 1,
                                  tzinfo=timezone.utc)
            except (ValueError, TypeError):
                continue
            if 2000 <= dt.year <= datetime.now(timezone.utc).year + 1:
                found.append(dt)
    return found


def primary_date(text: str) -> Optional[datetime]:
    """Pick a representative document date.

    Prefer a date near an "as of"/"period ended" cue; otherwise take the latest
    date found (financial statements typically headline their period end).
    """
    if not text:
        return None
    lowered = text[:20000].lower()
    cue = re.search(
        r"(?:as of|period ended|for the (?:year|quarter|period) ended|dated)\s+"
        r"([^\n.]{4,40})",
        lowered,
    )
    if cue:
        cue_dates = detect_dates(cue.group(1))
        if cue_dates:
            return cue_dates[0]
    dates = detect_dates(text)
    return max(dates) if dates else None


# --- Title / counts ---------------------------------------------------------

def _title_from_filename(filename: str) -> str:
    stem = filename.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    stem = stem.rsplit(".", 1)[0] if "." in stem else stem
    stem = re.sub(r"[_\-]+", " ", stem)
    stem = re.sub(r"\s+", " ", stem).strip()
    return stem.title() if stem else filename


def detect_title(document: ParsedDocument) -> str:
    """Best-effort title: first short heading-like line, else the filename."""
    for element in document.elements[:5]:
        if not element.text:
            continue
        for line in element.text.splitlines():
            candidate = line.strip()
            if 3 <= len(candidate) <= 120 and not candidate.endswith((".", ",")):
                words = candidate.split()
                if 1 <= len(words) <= 16:
                    return candidate
        break
    return _title_from_filename(document.metadata.filename)


def _count_pages_slides(document: ParsedDocument) -> tuple[Optional[int], Optional[int]]:
    pages = [e.page for e in document.elements if e.page]
    slides = [e.slide for e in document.elements if e.slide]
    page_count = max(pages) if pages else None
    slide_count = max(slides) if slides else None
    return page_count, slide_count


# --- Extractor --------------------------------------------------------------

class MetadataExtractor:
    """Produces and enriches :class:`DocumentMetadata`."""

    def base_metadata(
        self,
        filename: str,
        content: bytes,
        declared_type: Optional[str] = None,
    ) -> DocumentMetadata:
        """Pre-parse metadata: format, size, content hash, declared type."""
        source_format = detect_format(filename, content)
        doc_type = DocumentType.other
        if declared_type:
            try:
                doc_type = DocumentType(declared_type)
            except ValueError:
                doc_type = DocumentType.other
        return DocumentMetadata(
            filename=filename.rsplit("/", 1)[-1].rsplit("\\", 1)[-1],
            source_format=source_format,
            document_type=doc_type,
            size_bytes=len(content),
            content_hash=content_hash(content),
        )

    def enrich(self, document: ParsedDocument) -> None:
        """Post-parse enrichment; mutates ``document.metadata`` in place."""
        meta = document.metadata
        text = document.full_text or "\n".join(
            e.text for e in document.elements if e.text
        )

        # Only override an unclassified/other type; respect a declared one.
        if meta.document_type is DocumentType.other:
            meta.document_type = classify_type(meta.filename, text)

        if not meta.title:
            meta.title = detect_title(document)

        if meta.created_date is None:
            meta.created_date = primary_date(text)

        page_count, slide_count = _count_pages_slides(document)
        if page_count is not None:
            meta.page_count = page_count
        if slide_count is not None:
            meta.extra.setdefault("slide_count", slide_count)
            if meta.page_count is None:
                meta.page_count = slide_count
