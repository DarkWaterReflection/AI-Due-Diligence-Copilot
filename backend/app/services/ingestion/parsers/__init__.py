"""Document format parsers.

Public contract with the ingestion pipeline (doc-processing agent):
``get_parsers()`` returns instances of every available ``DocumentParser``.
The pipeline routes each uploaded file to the first parser whose ``supports``
returns True, so ordering here is significant: specific formats precede the
plain-text catch-all.
"""

from __future__ import annotations

from ...interfaces import DocumentParser
from .csv_md import CSVParser, MarkdownParser, TextParser
from .docx import DOCXParser
from .ocr import ImageParser
from .pdf import PDFParser
from .pptx import PPTXParser
from .xlsx import XLSXParser


def get_parsers() -> list[DocumentParser]:
    """Return one instance of every parser, in routing-priority order."""
    return [
        PDFParser(),
        PPTXParser(),
        DOCXParser(),
        XLSXParser(),
        CSVParser(),
        MarkdownParser(),
        ImageParser(),
        TextParser(),
    ]


__all__ = [
    "get_parsers",
    "PDFParser",
    "PPTXParser",
    "DOCXParser",
    "XLSXParser",
    "CSVParser",
    "MarkdownParser",
    "TextParser",
    "ImageParser",
]
