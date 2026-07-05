"""DOCX parser.

Extracts paragraphs with heading-structure awareness (Heading 1..N become
section markers) and tables. Text elements carry the current section path so
downstream chunking/citation can reference document structure.
Never raises on malformed input.
"""

from __future__ import annotations

import io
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


class DOCXParser(DocumentParser):
    """Parses Word documents into structured text and table elements."""

    def supports(self, source_format: SourceFormat, filename: str) -> bool:
        return source_format == SourceFormat.docx or filename.lower().endswith(
            (".docx", ".docm")
        )

    async def parse(
        self, content: bytes, filename: str, metadata: DocumentMetadata
    ) -> ParsedDocument:
        metadata.source_format = SourceFormat.docx
        metadata.size_bytes = metadata.size_bytes or len(content)
        warnings: list[str] = []
        elements: list[ParsedElement] = []
        tables: list[ParsedTable] = []

        try:
            from docx import Document  # type: ignore
        except Exception as exc:  # pragma: no cover - dep guard
            warnings.append(f"python-docx unavailable: {exc}")
            return ParsedDocument(metadata=metadata, parse_warnings=warnings)

        try:
            doc = Document(io.BytesIO(content))
        except Exception as exc:
            warnings.append(f"DOCX could not be opened: {exc}")
            return ParsedDocument(metadata=metadata, parse_warnings=warnings)

        self._extract_core_props(doc, metadata)
        current_section: Optional[str] = None

        # Paragraphs (with heading detection).
        for para in doc.paragraphs:
            text = clean_text(para.text)
            if not text:
                continue
            style = self._style_name(para)
            heading_level = self._heading_level(style)
            if heading_level is not None:
                current_section = text
                elements.append(
                    ParsedElement(
                        element_type=ElementType.text,
                        text=text,
                        section=current_section,
                        metadata={"heading_level": heading_level, "kind": "heading"},
                    )
                )
            else:
                elements.append(
                    ParsedElement(
                        element_type=ElementType.text,
                        text=text,
                        section=current_section,
                    )
                )

        # Tables (python-docx keeps them separate from paragraph flow).
        for tbl in doc.tables:
            parsed = self._parse_table(tbl)
            if parsed is None:
                continue
            tables.append(parsed)
            elements.append(
                ParsedElement(
                    element_type=ElementType.table,
                    table=parsed,
                    section=current_section,
                )
            )

        text_parts = [
            e.text for e in elements
            if e.element_type == ElementType.text and e.text
        ]
        full_text = "\n\n".join(text_parts) if text_parts else None
        return ParsedDocument(
            metadata=metadata,
            elements=elements,
            full_text=full_text,
            tables=tables,
            parse_warnings=warnings,
        )

    # --- helpers -----------------------------------------------------------

    @staticmethod
    def _style_name(para) -> str:
        try:
            return para.style.name or ""
        except Exception:
            return ""

    @staticmethod
    def _heading_level(style_name: str) -> Optional[int]:
        if not style_name:
            return None
        lowered = style_name.lower()
        if lowered == "title":
            return 0
        if lowered.startswith("heading"):
            digits = "".join(ch for ch in style_name if ch.isdigit())
            if digits:
                try:
                    return int(digits)
                except ValueError:
                    return 1
            return 1
        return None

    def _parse_table(self, table) -> Optional[ParsedTable]:
        try:
            grid: list[list[str]] = []
            for row in table.rows:
                grid.append([clean_text(cell.text) for cell in row.cells])
        except Exception:
            return None
        if not grid:
            return None
        headers = grid[0]
        body = grid[1:] if len(grid) > 1 else []
        return make_table(headers, body)

    @staticmethod
    def _extract_core_props(doc, metadata: DocumentMetadata) -> None:
        try:
            props = doc.core_properties
        except Exception:
            return
        if not metadata.title and getattr(props, "title", None):
            metadata.title = props.title
        if not metadata.author and getattr(props, "author", None):
            metadata.author = props.author
        if metadata.created_date is None and getattr(props, "created", None):
            metadata.created_date = props.created
