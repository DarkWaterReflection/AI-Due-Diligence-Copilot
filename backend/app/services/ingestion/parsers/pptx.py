"""PPTX parser (pitch decks, board decks).

Extracts, per slide: title/body text (as one text element), speaker notes and
tables. Every element carries its 1-based ``slide`` number for citation.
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


class PPTXParser(DocumentParser):
    """Parses PowerPoint decks into slide-level elements."""

    def supports(self, source_format: SourceFormat, filename: str) -> bool:
        return source_format == SourceFormat.pptx or filename.lower().endswith(
            (".pptx", ".pptm")
        )

    async def parse(
        self, content: bytes, filename: str, metadata: DocumentMetadata
    ) -> ParsedDocument:
        metadata.source_format = SourceFormat.pptx
        metadata.size_bytes = metadata.size_bytes or len(content)
        warnings: list[str] = []
        elements: list[ParsedElement] = []
        tables: list[ParsedTable] = []

        try:
            from pptx import Presentation  # type: ignore
        except Exception as exc:  # pragma: no cover - dep guard
            warnings.append(f"python-pptx unavailable: {exc}")
            return ParsedDocument(metadata=metadata, parse_warnings=warnings)

        try:
            prs = Presentation(io.BytesIO(content))
        except Exception as exc:
            warnings.append(f"PPTX could not be opened: {exc}")
            return ParsedDocument(metadata=metadata, parse_warnings=warnings)

        slides = list(prs.slides)
        metadata.page_count = len(slides)

        for idx, slide in enumerate(slides):
            slide_no = idx + 1
            self._parse_slide(slide, slide_no, elements, tables, warnings)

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

    def _parse_slide(
        self,
        slide,
        slide_no: int,
        elements: list[ParsedElement],
        tables: list[ParsedTable],
        warnings: list[str],
    ) -> None:
        text_chunks: list[str] = []
        try:
            shapes = list(slide.shapes)
        except Exception as exc:
            warnings.append(f"Slide {slide_no}: shapes unreadable ({exc}).")
            shapes = []

        for shape in shapes:
            try:
                self._parse_shape(shape, slide_no, text_chunks, elements, tables)
            except Exception as exc:
                warnings.append(f"Slide {slide_no}: shape parse failed ({exc}).")

        if text_chunks:
            elements.append(
                ParsedElement(
                    element_type=ElementType.text,
                    text="\n".join(text_chunks),
                    slide=slide_no,
                )
            )

        notes = self._speaker_notes(slide)
        if notes:
            elements.append(
                ParsedElement(
                    element_type=ElementType.text,
                    text=notes,
                    slide=slide_no,
                    section="speaker_notes",
                    metadata={"kind": "speaker_notes"},
                )
            )

    def _parse_shape(
        self,
        shape,
        slide_no: int,
        text_chunks: list[str],
        elements: list[ParsedElement],
        tables: list[ParsedTable],
    ) -> None:
        if getattr(shape, "has_table", False):
            tbl = self._shape_table(shape, slide_no)
            if tbl is not None:
                tables.append(tbl)
                elements.append(
                    ParsedElement(
                        element_type=ElementType.table,
                        table=tbl,
                        slide=slide_no,
                    )
                )
            return

        if getattr(shape, "has_text_frame", False):
            text = clean_text(shape.text_frame.text)
            if text:
                text_chunks.append(text)
            return

        # Picture shapes: record as image elements (metadata only).
        shape_type = getattr(shape, "shape_type", None)
        if shape_type is not None and str(shape_type).startswith("PICTURE"):
            name = getattr(shape, "name", None) or f"slide{slide_no}_picture"
            elements.append(
                ParsedElement(
                    element_type=ElementType.image,
                    image_ref=name,
                    image_caption=f"Picture on slide {slide_no}",
                    slide=slide_no,
                )
            )

    def _shape_table(self, shape, slide_no: int) -> Optional[ParsedTable]:
        table = shape.table
        rows_iter = list(table.rows)
        if not rows_iter:
            return None
        grid: list[list[str]] = []
        for row in rows_iter:
            grid.append([clean_text(cell.text) for cell in row.cells])
        headers = grid[0] if grid else []
        body = grid[1:] if len(grid) > 1 else []
        return make_table(headers, body, page=slide_no)

    def _speaker_notes(self, slide) -> Optional[str]:
        try:
            if not slide.has_notes_slide:
                return None
            notes_frame = slide.notes_slide.notes_text_frame
            if notes_frame is None:
                return None
            return clean_text(notes_frame.text) or None
        except Exception:
            return None
