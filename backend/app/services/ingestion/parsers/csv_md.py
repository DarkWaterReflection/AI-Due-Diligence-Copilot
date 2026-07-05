"""CSV, Markdown and plain-text parsers.

- CSV: parsed via pandas into a single ``ParsedTable`` with normalized cells.
- Markdown: split into sectioned text elements on ATX headings (``#``..``######``),
  with fenced code blocks left intact.
- TXT: emitted as one text element (paragraph-preserving).

All degrade gracefully and never raise on malformed input.
"""

from __future__ import annotations

import io
import re
from typing import Optional

from ....models.document import (
    DocumentMetadata,
    ElementType,
    ParsedDocument,
    ParsedElement,
    ParsedTable,
    SourceFormat,
)
from ...interfaces import DocumentParser
from .table_utils import clean_text, make_table

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
_FENCE_RE = re.compile(r"^\s*(```|~~~)")


def _decode(content: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return content.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return content.decode("utf-8", errors="replace")


class CSVParser(DocumentParser):
    """Parses CSV files into a normalized ``ParsedTable``."""

    def supports(self, source_format: SourceFormat, filename: str) -> bool:
        return source_format == SourceFormat.csv or filename.lower().endswith(
            (".csv", ".tsv")
        )

    async def parse(
        self, content: bytes, filename: str, metadata: DocumentMetadata
    ) -> ParsedDocument:
        metadata.source_format = SourceFormat.csv
        metadata.size_bytes = metadata.size_bytes or len(content)
        warnings: list[str] = []
        elements: list[ParsedElement] = []
        tables: list[ParsedTable] = []

        sep = "\t" if filename.lower().endswith(".tsv") else None
        table = self._read_csv(content, filename, sep, warnings)
        if table is not None:
            tables.append(table)
            elements.append(
                ParsedElement(element_type=ElementType.table, table=table)
            )

        full_text = table.markdown if table and table.markdown else None
        return ParsedDocument(
            metadata=metadata,
            elements=elements,
            full_text=full_text,
            tables=tables,
            parse_warnings=warnings,
        )

    def _read_csv(
        self,
        content: bytes,
        filename: str,
        sep: Optional[str],
        warnings: list[str],
    ) -> Optional[ParsedTable]:
        try:
            import pandas as pd  # type: ignore
        except Exception as exc:  # pragma: no cover - dep guard
            warnings.append(f"pandas unavailable; CSV parsed as text: {exc}")
            return self._fallback_csv(content, sep, warnings)
        try:
            df = pd.read_csv(
                io.BytesIO(content),
                sep=sep,
                engine="python",
                dtype=str,
                keep_default_na=False,
                skip_blank_lines=True,
            )
        except Exception as exc:
            warnings.append(f"pandas failed to parse CSV: {exc}")
            return self._fallback_csv(content, sep, warnings)

        headers = [clean_text(c) for c in df.columns.tolist()]
        rows = df.astype(str).values.tolist()
        if not headers and not rows:
            warnings.append("CSV contained no data.")
            return None
        return make_table(headers, rows, caption=filename)

    @staticmethod
    def _fallback_csv(
        content: bytes, sep: Optional[str], warnings: list[str]
    ) -> Optional[ParsedTable]:
        import csv as _csv

        text = _decode(content)
        delimiter = sep or ","
        try:
            reader = list(_csv.reader(io.StringIO(text), delimiter=delimiter))
        except Exception as exc:
            warnings.append(f"CSV fallback reader failed: {exc}")
            return None
        reader = [r for r in reader if any(clean_text(c) for c in r)]
        if not reader:
            return None
        headers = reader[0]
        body = reader[1:]
        return make_table(headers, body)


class MarkdownParser(DocumentParser):
    """Parses Markdown into heading-delimited section text elements."""

    def supports(self, source_format: SourceFormat, filename: str) -> bool:
        return source_format == SourceFormat.markdown or filename.lower().endswith(
            (".md", ".markdown", ".mdown")
        )

    async def parse(
        self, content: bytes, filename: str, metadata: DocumentMetadata
    ) -> ParsedDocument:
        metadata.source_format = SourceFormat.markdown
        metadata.size_bytes = metadata.size_bytes or len(content)
        text = _decode(content)
        elements: list[ParsedElement] = []

        for section, body in self._split_sections(text):
            body = body.strip()
            if not body and not section:
                continue
            elements.append(
                ParsedElement(
                    element_type=ElementType.text,
                    text=(f"{section}\n{body}".strip() if section else body),
                    section=section or None,
                )
            )

        if not elements and text.strip():
            elements.append(
                ParsedElement(element_type=ElementType.text, text=text.strip())
            )

        return ParsedDocument(
            metadata=metadata,
            elements=elements,
            full_text=text.strip() or None,
            tables=[],
            parse_warnings=[],
        )

    @staticmethod
    def _split_sections(text: str) -> list[tuple[Optional[str], str]]:
        sections: list[tuple[Optional[str], str]] = []
        current_heading: Optional[str] = None
        buffer: list[str] = []
        in_fence = False

        def flush() -> None:
            if current_heading is not None or any(l.strip() for l in buffer):
                sections.append((current_heading, "\n".join(buffer)))

        for line in text.splitlines():
            if _FENCE_RE.match(line):
                in_fence = not in_fence
                buffer.append(line)
                continue
            heading = None if in_fence else _HEADING_RE.match(line)
            if heading:
                flush()
                current_heading = clean_text(heading.group(2))
                buffer = []
            else:
                buffer.append(line)
        flush()
        return sections


class TextParser(DocumentParser):
    """Parses plain-text (.txt) files into a single text element."""

    def supports(self, source_format: SourceFormat, filename: str) -> bool:
        return source_format == SourceFormat.txt or filename.lower().endswith(
            (".txt", ".text", ".log")
        )

    async def parse(
        self, content: bytes, filename: str, metadata: DocumentMetadata
    ) -> ParsedDocument:
        metadata.source_format = SourceFormat.txt
        metadata.size_bytes = metadata.size_bytes or len(content)
        text = _decode(content).strip()
        elements: list[ParsedElement] = []
        if text:
            elements.append(
                ParsedElement(element_type=ElementType.text, text=text)
            )
        return ParsedDocument(
            metadata=metadata,
            elements=elements,
            full_text=text or None,
            tables=[],
            parse_warnings=[],
        )
