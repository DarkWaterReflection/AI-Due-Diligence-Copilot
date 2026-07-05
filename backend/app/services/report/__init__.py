"""Report package: assembles the 13-section Investment Committee report and
exports it to PDF / Markdown / HTML.

Binding contract for the rest of the app::

    from app.services.report import create_report_generator, create_report_exporters
    generator = create_report_generator(llm)      # -> ReportGenerator
    exporters = create_report_exporters()          # -> list[ReportExporter]
"""

from __future__ import annotations

from .exporters import (
    HTMLExporter,
    MarkdownExporter,
    PDFExporter,
    create_report_exporters,
)
from .generator import DefaultReportGenerator, create_report_generator

__all__ = [
    "create_report_generator",
    "create_report_exporters",
    "DefaultReportGenerator",
    "PDFExporter",
    "MarkdownExporter",
    "HTMLExporter",
]
