"""Standalone image parser (PNG/JPG/…) plus shared OCR helpers.

OCR runs through pytesseract, which requires the Tesseract binary on the host.
That binary is frequently absent (notably on Windows dev boxes), so every OCR
path degrades gracefully: on failure we return no text and a warning string
rather than raising.
"""

from __future__ import annotations

import io
from typing import Optional

from ....models.document import (
    DocumentMetadata,
    ElementType,
    ParsedDocument,
    ParsedElement,
    SourceFormat,
)
from ...interfaces import DocumentParser

_IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tiff", ".tif", ".webp")


def ocr_image_bytes(content: bytes) -> tuple[Optional[str], Optional[str]]:
    """OCR raw image bytes.

    Returns ``(text, warning)``. On any failure (missing Tesseract binary,
    unreadable image, import error) ``text`` is ``None`` and ``warning``
    describes the degradation. Never raises.
    """
    try:
        from PIL import Image  # type: ignore
    except Exception as exc:  # pragma: no cover - dep guard
        return None, f"OCR unavailable: Pillow import failed ({exc})."
    try:
        image = Image.open(io.BytesIO(content))
        image.load()
    except Exception as exc:
        return None, f"OCR skipped: image could not be decoded ({exc})."
    return ocr_pil_image(image)


def ocr_pil_image(image) -> tuple[Optional[str], Optional[str]]:
    """OCR an already-decoded PIL image. Returns ``(text, warning)``."""
    try:
        import pytesseract  # type: ignore
    except Exception as exc:  # pragma: no cover - dep guard
        return None, f"OCR unavailable: pytesseract import failed ({exc})."
    try:
        text = pytesseract.image_to_string(image)
    except Exception as exc:
        # Most commonly TesseractNotFoundError when the binary is absent.
        return None, (
            "OCR skipped: Tesseract engine unavailable "
            f"({type(exc).__name__}: {exc})."
        )
    text = (text or "").strip()
    return (text or None), None


class ImageParser(DocumentParser):
    """Parses standalone raster images into a single OCR text element."""

    def supports(self, source_format: SourceFormat, filename: str) -> bool:
        if source_format == SourceFormat.image:
            return True
        return filename.lower().endswith(_IMAGE_EXTS)

    async def parse(
        self, content: bytes, filename: str, metadata: DocumentMetadata
    ) -> ParsedDocument:
        metadata.source_format = SourceFormat.image
        metadata.size_bytes = metadata.size_bytes or len(content)
        warnings: list[str] = []
        elements: list[ParsedElement] = []

        # Always record the image itself as an element (metadata only).
        elements.append(
            ParsedElement(
                element_type=ElementType.image,
                image_ref=filename,
                image_caption=f"Image file: {filename}",
                metadata={"bytes": len(content)},
            )
        )

        text, warning = ocr_image_bytes(content)
        if warning:
            warnings.append(warning)
        if text:
            elements.append(
                ParsedElement(
                    element_type=ElementType.text,
                    text=text,
                    ocr_used=True,
                )
            )

        return ParsedDocument(
            metadata=metadata,
            elements=elements,
            full_text=text or None,
            tables=[],
            parse_warnings=warnings,
        )
