"""Report exporters: render an ``InvestmentReport`` to Markdown, HTML or PDF.

Each exporter implements the :class:`ReportExporter` contract
(``supports`` / ``export`` -> ``(bytes, filename)``). The section ``content`` on
the report is already Markdown (produced by the generator + rendering helpers),
so the Markdown exporter is the canonical projection and HTML/PDF are derived
from the same source:

* Markdown — assemble title, metadata banner and the 13 sections verbatim.
* HTML     — convert the assembled Markdown to a self-contained, styled page.
* PDF      — lay out via ReportLab using the shared :mod:`pdf_layout` helpers
             (title page, table of contents, page-numbered canvas, Markdown
             tables rendered as real PDF tables).

None of the exporters raise on sparse input: an empty report still produces a
structurally valid document.
"""

from __future__ import annotations

import io
import re
from typing import Optional

from ...models.report import ExportFormat, InvestmentReport
from ..interfaces import ReportExporter
from . import pdf_layout, rendering


def _slug(report: InvestmentReport) -> str:
    """A filesystem-safe base filename derived from the company/report id."""
    base = report.company_name or "investment-report"
    base = re.sub(r"[^A-Za-z0-9]+", "-", base).strip("-").lower() or "investment-report"
    return f"{base}-{report.report_id[:8]}"


def _verdict_label(report: InvestmentReport) -> str:
    rec = report.recommendation
    if rec is None or getattr(rec, "verdict", None) is None:
        return "Not determined"
    try:
        return rendering.verdict_label(rec.verdict)
    except Exception:  # noqa: BLE001 - never let labeling break an export
        return str(getattr(rec.verdict, "value", rec.verdict))


def _assemble_markdown(report: InvestmentReport) -> str:
    parts: list[str] = [f"# {report.title}"]
    meta: list[str] = []
    if report.company_name:
        meta.append(f"**Company:** {report.company_name}")
    generated = report.generated_at
    try:
        generated_str = generated.strftime("%d %B %Y %H:%M UTC")
    except Exception:  # noqa: BLE001
        generated_str = str(generated)
    meta.append(f"**Generated:** {generated_str}")
    if report.recommendation is not None:
        rec = report.recommendation
        meta.append(
            f"**Recommendation:** {_verdict_label(report)} · "
            f"**Confidence:** {rec.confidence_score:.0f} / 100"
        )
    elif report.confidence_score is not None:
        meta.append(f"**Confidence:** {report.confidence_score:.0f} / 100")
    parts.append("  \n".join(meta))
    parts.append(
        "_Confidential — prepared for investment decision-making. "
        "All conclusions are traced to source evidence._"
    )

    # Table of contents.
    toc_lines = ["## Contents", ""]
    for section in report.sections:
        toc_lines.append(f"{section.order}. {section.heading}")
    parts.append("\n".join(toc_lines))

    for section in report.sections:
        parts.append(f"## {section.order}. {section.heading}\n\n{section.content}")

    return "\n\n---\n\n".join(parts).strip() + "\n"


_HTML_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>{title}</title>
<style>
  :root {{ color-scheme: light; }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    color: #1a2230; background: #f7f9fc; line-height: 1.6;
    max-width: 900px; margin: 0 auto; padding: 40px 24px;
  }}
  h1 {{ color: #1f4e79; font-size: 2rem; border-bottom: 3px solid #1f4e79; padding-bottom: 8px; }}
  h2 {{ color: #1f4e79; font-size: 1.35rem; margin-top: 2.2rem; border-bottom: 1px solid #d7dde5; padding-bottom: 4px; }}
  h3 {{ color: #1a2230; font-size: 1.05rem; margin-top: 1.4rem; }}
  table {{ border-collapse: collapse; width: 100%; margin: 1rem 0; font-size: 0.92rem; }}
  th, td {{ border: 1px solid #d7dde5; padding: 7px 10px; text-align: left; vertical-align: top; }}
  th {{ background: #1f4e79; color: #fff; }}
  tr:nth-child(even) td {{ background: #eef2f7; }}
  blockquote {{ color: #5b6675; border-left: 3px solid #d7dde5; margin: 1rem 0; padding: 4px 16px; }}
  code {{ background: #eef2f7; padding: 1px 5px; border-radius: 4px; font-size: 0.9em; }}
  hr {{ border: none; border-top: 1px solid #d7dde5; margin: 2rem 0; }}
  a {{ color: #1f4e79; }}
  .footer {{ margin-top: 3rem; padding-top: 1rem; border-top: 1px solid #d7dde5;
             color: #5b6675; font-size: 0.85rem; }}
</style>
</head>
<body>
{body}
<div class="footer">AI Due Diligence Copilot — Confidential. All conclusions are traced to source evidence.</div>
</body>
</html>
"""


class MarkdownExporter(ReportExporter):
    """Export the report as a single Markdown document."""

    def supports(self, fmt: ExportFormat) -> bool:
        return fmt == ExportFormat.markdown

    async def export(
        self, report: InvestmentReport, fmt: ExportFormat
    ) -> tuple[bytes, str]:
        md = _assemble_markdown(report)
        return md.encode("utf-8"), f"{_slug(report)}.md"


class HTMLExporter(ReportExporter):
    """Export the report as a self-contained, styled HTML page."""

    def supports(self, fmt: ExportFormat) -> bool:
        return fmt == ExportFormat.html

    async def export(
        self, report: InvestmentReport, fmt: ExportFormat
    ) -> tuple[bytes, str]:
        import markdown as md_lib

        body = md_lib.markdown(
            _assemble_markdown(report),
            extensions=["tables", "fenced_code", "sane_lists"],
        )
        html = _HTML_TEMPLATE.format(title=_escape_title(report.title), body=body)
        return html.encode("utf-8"), f"{_slug(report)}.html"


class PDFExporter(ReportExporter):
    """Export the report as a paginated, styled PDF via ReportLab."""

    def supports(self, fmt: ExportFormat) -> bool:
        return fmt == ExportFormat.pdf

    async def export(
        self, report: InvestmentReport, fmt: ExportFormat
    ) -> tuple[bytes, str]:
        from reportlab.lib.units import mm
        from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

        styles = pdf_layout.build_styles()
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=pdf_layout.PAGE_SIZE,
            leftMargin=pdf_layout.MARGIN,
            rightMargin=pdf_layout.MARGIN,
            topMargin=pdf_layout.MARGIN,
            bottomMargin=pdf_layout.MARGIN + 6 * mm,
            title=report.title,
            author="AI Due Diligence Copilot",
        )

        flow: list = []
        flow.extend(pdf_layout.title_page(report, styles, _verdict_label(report)))
        flow.append(PageBreak())
        flow.extend(pdf_layout.toc(report, styles))
        flow.append(PageBreak())

        for idx, section in enumerate(report.sections):
            flow.append(
                Paragraph(f"{section.order}. {section.heading}", styles["h2"])
            )
            flow.extend(pdf_layout.markdown_to_flowables(section.content, styles))
            if idx != len(report.sections) - 1:
                flow.append(Spacer(1, 4 * mm))

        doc.build(flow, canvasmaker=pdf_layout.NumberedCanvas)
        return buffer.getvalue(), f"{_slug(report)}.pdf"


def _escape_title(title: str) -> str:
    return (
        title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    )


def create_report_exporters() -> list[ReportExporter]:
    """Factory returning one exporter per supported format (binding contract)."""
    return [PDFExporter(), MarkdownExporter(), HTMLExporter()]
