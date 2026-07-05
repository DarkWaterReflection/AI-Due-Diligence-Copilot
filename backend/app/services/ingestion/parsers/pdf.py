"""PDF parser.

Strategy per page:
1. Extract text with ``pypdf``.
2. Extract tables with ``pdfplumber`` (kept as structured ``ParsedTable``).
3. If a page yields no extractable text, fall back to OCR (rasterize is not
   available without extra deps, so we OCR any embedded page images instead and
   record a warning). OCR is wrapped so a missing Tesseract binary degrades
   gracefully.
4. Record embedded images as image elements (metadata only — no disk writes).

Never raises on malformed input: failures become ``parse_warnings``.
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
from .ocr import ocr_image_bytes
from .table_utils import make_table, rows_are_empty


class PDFParser(DocumentParser):
    """Parses PDF files into page-level text, tables and image elements."""

    def supports(self, source_format: SourceFormat, filename: str) -> bool:
        return source_format == SourceFormat.pdf or filename.lower().endswith(
            ".pdf"
        )

    async def parse(
        self, content: bytes, filename: str, metadata: DocumentMetadata
    ) -> ParsedDocument:
        metadata.source_format = SourceFormat.pdf
        metadata.size_bytes = metadata.size_bytes or len(content)
        warnings: list[str] = []
        elements: list[ParsedElement] = []
        tables: list[ParsedTable] = []

        page_texts = self._extract_text_pages(content, warnings)
        page_tables = self._extract_tables(content, warnings)
        page_count = max(len(page_texts), max(page_tables.keys(), default=0))
        metadata.page_count = page_count or metadata.page_count

        for page_no in range(1, (page_count or 0) + 1):
            text = page_texts[page_no - 1] if page_no <= len(page_texts) else ""

            if text and text.strip():
                elements.append(
                    ParsedElement(
                        element_type=ElementType.text,
                        text=text.strip(),
                        page=page_no,
                    )
                )
            else:
                self._ocr_fallback(content, page_no, elements, warnings)

            for tbl in page_tables.get(page_no, []):
                tables.append(tbl)
                elements.append(
                    ParsedElement(
                        element_type=ElementType.table,
                        table=tbl,
                        page=page_no,
                    )
                )

        self._extract_images(content, elements, warnings)

        text_parts = [e.text for e in elements if e.element_type == ElementType.text and e.text]
        full_text = "\n\n".join(text_parts) if text_parts else None
        return ParsedDocument(
            metadata=metadata,
            elements=elements,
            full_text=full_text,
            tables=tables,
            parse_warnings=warnings,
        )

    # --- extraction helpers ------------------------------------------------

    def _extract_text_pages(
        self, content: bytes, warnings: list[str]
    ) -> list[str]:
        try:
            from pypdf import PdfReader  # type: ignore
        except Exception as exc:  # pragma: no cover - dep guard
            warnings.append(f"pypdf unavailable: {exc}")
            return []
        try:
            reader = PdfReader(io.BytesIO(content))
            pages: list[str] = []
            for idx, page in enumerate(reader.pages):
                try:
                    pages.append(page.extract_text() or "")
                except Exception as exc:
                    pages.append("")
                    warnings.append(f"Text extraction failed on page {idx + 1}: {exc}")
            return pages
        except Exception as exc:
            warnings.append(f"PDF could not be read by pypdf: {exc}")
            return []

    def _extract_tables(
        self, content: bytes, warnings: list[str]
    ) -> dict[int, list[ParsedTable]]:
        result: dict[int, list[ParsedTable]] = {}
        try:
            import pdfplumber  # type: ignore
        except Exception as exc:  # pragma: no cover - dep guard
            warnings.append(f"pdfplumber unavailable; tables skipped: {exc}")
            return result
        try:
            with pdfplumber.open(io.BytesIO(content)) as pdf:
                for idx, page in enumerate(pdf.pages):
                    page_no = idx + 1
                    try:
                        raw_tables = page.extract_tables() or []
                    except Exception as exc:
                        warnings.append(f"Table extraction failed on page {page_no}: {exc}")
                        continue
                    for raw in raw_tables:
                        if not raw or rows_are_empty(raw):
                            continue
                        headers = raw[0]
                        body = raw[1:] if len(raw) > 1 else []
                        result.setdefault(page_no, []).append(
                            make_table(headers, body, page=page_no)
                        )
        except Exception as exc:
            warnings.append(f"pdfplumber could not open document: {exc}")
        return result

    def _ocr_fallback(
        self,
        content: bytes,
        page_no: int,
        elements: list[ParsedElement],
        warnings: list[str],
    ) -> None:
        """OCR embedded images of a text-less page; degrade gracefully."""
        images = self._page_image_bytes(content, page_no)
        if not images:
            warnings.append(
                f"Page {page_no} had no extractable text and no rasterizable "
                "image for OCR; page left empty."
            )
            return
        ocr_text_parts: list[str] = []
        for img_bytes in images:
            text, warning = ocr_image_bytes(img_bytes)
            if warning:
                warnings.append(f"Page {page_no} OCR: {warning}")
            if text:
                ocr_text_parts.append(text)
        if ocr_text_parts:
            elements.append(
                ParsedElement(
                    element_type=ElementType.text,
                    text="\n".join(ocr_text_parts),
                    page=page_no,
                    ocr_used=True,
                )
            )
        else:
            warnings.append(
                f"Page {page_no} produced no text via extraction or OCR."
            )

    def _page_image_bytes(self, content: bytes, page_no: int) -> list[bytes]:
        """Return raw bytes of images embedded on a given 1-based page."""
        try:
            from pypdf import PdfReader  # type: ignore

            reader = PdfReader(io.BytesIO(content))
            if page_no - 1 >= len(reader.pages):
                return []
            page = reader.pages[page_no - 1]
            out: list[bytes] = []
            for image in getattr(page, "images", []) or []:
                try:
                    out.append(image.data)
                except Exception:
                    continue
            return out
        except Exception:
            return []

    def _extract_images(
        self,
        content: bytes,
        elements: list[ParsedElement],
        warnings: list[str],
    ) -> None:
        """Record embedded images as image elements (metadata only)."""
        try:
            from pypdf import PdfReader  # type: ignore

            reader = PdfReader(io.BytesIO(content))
        except Exception as exc:  # pragma: no cover - dep guard
            warnings.append(f"Image inventory skipped: {exc}")
            return
        for idx, page in enumerate(reader.pages):
            page_no = idx + 1
            try:
                images = getattr(page, "images", []) or []
            except Exception:
                continue
            for img_idx, image in enumerate(images):
                name = getattr(image, "name", None) or f"page{page_no}_img{img_idx + 1}"
                size = 0
                try:
                    size = len(image.data)
                except Exception:
                    pass
                elements.append(
                    ParsedElement(
                        element_type=ElementType.image,
                        image_ref=f"{name}",
                        image_caption=f"Embedded image on page {page_no}",
                        page=page_no,
                        metadata={"bytes": size},
                    )
                )
