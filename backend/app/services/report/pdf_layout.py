"""ReportLab layout helpers for PDF export.

Keeps the PDF exporter thin: this module owns the paragraph styles, the
page-numbered canvas, the title page / table of contents, and a small
Markdown-to-flowables parser that turns the section markdown produced by the
generator (headings, paragraphs, bullet/numbered lists and pipe tables) into
ReportLab flowables. Because risk and financial sections are emitted as
Markdown tables, they render here as real, styled PDF tables.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import TYPE_CHECKING

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as _canvas
from reportlab.platypus import (
    Flowable,
    HRFlowable,
    ListFlowable,
    ListItem,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

if TYPE_CHECKING:  # pragma: no cover
    from ...models.report import InvestmentReport

PAGE_SIZE = A4
MARGIN = 18 * mm
CONTENT_WIDTH = PAGE_SIZE[0] - 2 * MARGIN

_ACCENT = colors.HexColor("#1f4e79")
_INK = colors.HexColor("#1a2230")
_MUTED = colors.HexColor("#5b6675")
_LINE = colors.HexColor("#d7dde5")
_PANEL = colors.HexColor("#f2f5f8")

_EVIDENCE_COLORS = {
    "Verified Fact": colors.HexColor("#226b3a"),
    "Reasonable Inference": colors.HexColor("#1f4e79"),
    "Open Assumption": colors.HexColor("#8a5a00"),
}
_SEVERITY_COLORS = {
    "Critical": colors.HexColor("#8b1a1a"),
    "High": colors.HexColor("#b45309"),
    "Moderate": colors.HexColor("#8a6d00"),
    "Low": colors.HexColor("#226b3a"),
}

_EVIDENCE_RE = re.compile(
    r"\[(Verified Fact|Reasonable Inference|Open Assumption)\]"
)


def build_styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    styles: dict[str, ParagraphStyle] = {}
    styles["title"] = ParagraphStyle(
        "DDTitle", parent=base["Title"], fontSize=24, textColor=_ACCENT,
        spaceAfter=10, leading=28,
    )
    styles["subtitle"] = ParagraphStyle(
        "DDSubtitle", parent=base["Normal"], fontSize=12, textColor=_MUTED,
        alignment=TA_CENTER, spaceAfter=4,
    )
    styles["h2"] = ParagraphStyle(
        "DDH2", parent=base["Heading2"], fontSize=15, textColor=_ACCENT,
        spaceBefore=16, spaceAfter=6, leading=18,
    )
    styles["h3"] = ParagraphStyle(
        "DDH3", parent=base["Heading3"], fontSize=12, textColor=_INK,
        spaceBefore=10, spaceAfter=4,
    )
    styles["body"] = ParagraphStyle(
        "DDBody", parent=base["Normal"], fontSize=10, textColor=_INK,
        leading=15, spaceAfter=6, alignment=TA_LEFT,
    )
    styles["bullet"] = ParagraphStyle(
        "DDBullet", parent=styles["body"], spaceAfter=2, leading=14,
    )
    styles["cell"] = ParagraphStyle(
        "DDCell", parent=base["Normal"], fontSize=8.5, textColor=_INK, leading=11,
    )
    styles["cell_head"] = ParagraphStyle(
        "DDCellHead", parent=styles["cell"], textColor=colors.white,
        fontName="Helvetica-Bold",
    )
    styles["toc"] = ParagraphStyle(
        "DDToc", parent=styles["body"], spaceAfter=3,
    )
    return styles


class NumberedCanvas(_canvas.Canvas):
    """Canvas that stamps a ``Page X of Y`` footer on every page."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._saved_states: list[dict] = []

    def showPage(self) -> None:  # noqa: N802 (reportlab API)
        self._saved_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total = len(self._saved_states)
        for state in self._saved_states:
            self.__dict__.update(state)
            self._draw_footer(total)
            super().showPage()
        super().save()

    def _draw_footer(self, total: int) -> None:
        self.setFont("Helvetica", 8)
        self.setFillColor(_MUTED)
        self.setStrokeColor(_LINE)
        y = 12 * mm
        self.line(MARGIN, y + 4 * mm, PAGE_SIZE[0] - MARGIN, y + 4 * mm)
        self.drawString(MARGIN, y, "AI Due Diligence Copilot — Confidential")
        self.drawRightString(
            PAGE_SIZE[0] - MARGIN, y, f"Page {self._pageNumber} of {total}"
        )


# --- inline markdown --------------------------------------------------------


def _inline(text: str) -> str:
    """Convert inline markdown to ReportLab mini-markup, safely escaped."""
    out = (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    out = out.replace("\\|", "|")
    out = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", out)
    out = re.sub(r"`(.+?)`", r'<font face="Courier">\1</font>', out)
    out = re.sub(r"(?<!\w)_([^_]+)_(?!\w)", r"<i>\1</i>", out)
    out = out.replace("“", '"').replace("”", '"')

    def _badge(m: re.Match) -> str:
        label = m.group(1)
        color = _EVIDENCE_COLORS[label]
        return f'<b><font color="{color.hexval()}">[{label}]</font></b>'

    return _EVIDENCE_RE.sub(_badge, out)


# --- title page & TOC -------------------------------------------------------


def title_page(report: "InvestmentReport", styles: dict, verdict_label: str) -> list:
    flow: list = [Spacer(1, 60 * mm), Paragraph(report.title, styles["title"])]
    if report.company_name:
        flow.append(Paragraph(report.company_name, styles["subtitle"]))
    flow.append(Spacer(1, 6 * mm))
    flow.append(
        Paragraph("Investment Committee Report", styles["subtitle"])
    )
    generated = report.generated_at
    if isinstance(generated, datetime):
        generated = generated.strftime("%d %B %Y %H:%M UTC")
    flow.append(Paragraph(f"Generated {generated}", styles["subtitle"]))
    if report.recommendation is not None:
        flow.append(Spacer(1, 14 * mm))
        rec = report.recommendation
        banner = (
            f"<b>Recommendation:</b> {verdict_label} &nbsp;·&nbsp; "
            f"<b>Confidence:</b> {rec.confidence_score:.0f} / 100"
        )
        flow.append(Paragraph(banner, styles["subtitle"]))
    flow.append(Spacer(1, 30 * mm))
    flow.append(
        Paragraph(
            "<i>Confidential — prepared for investment decision-making. All "
            "conclusions are traced to source evidence.</i>",
            styles["subtitle"],
        )
    )
    return flow


def toc(report: "InvestmentReport", styles: dict) -> list:
    flow: list = [Paragraph("Contents", styles["h2"]), Spacer(1, 3 * mm)]
    for section in report.sections:
        flow.append(
            Paragraph(f"{section.order}. {section.heading}", styles["toc"])
        )
    return flow


# --- markdown block parsing -------------------------------------------------


def _is_table_line(line: str) -> bool:
    return line.strip().startswith("|") and line.strip().endswith("|")


def _is_separator(line: str) -> bool:
    return bool(re.fullmatch(r"[\s|:\-]+", line.strip())) and "-" in line


def _split_row(line: str) -> list[str]:
    cells = line.strip().strip("|").split("|")
    return [c.strip() for c in cells]


def _make_table(rows: list[list[str]], styles: dict) -> Table:
    header, *body = rows
    ncols = max(len(r) for r in rows)
    data: list[list] = []
    for r_index, row in enumerate(rows):
        padded = row + [""] * (ncols - len(row))
        style = styles["cell_head"] if r_index == 0 else styles["cell"]
        cells = []
        for c in padded:
            markup = _inline(c)
            if r_index > 0 and c in _SEVERITY_COLORS:
                color = _SEVERITY_COLORS[c]
                markup = f'<b><font color="{color.hexval()}">{c}</font></b>'
            cells.append(Paragraph(markup, style))
        data.append(cells)

    col_width = CONTENT_WIDTH / ncols
    table = Table(data, colWidths=[col_width] * ncols, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), _ACCENT),
                ("GRID", (0, 0), (-1, -1), 0.5, _LINE),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _PANEL]),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return table


def markdown_to_flowables(md: str, styles: dict) -> list[Flowable]:
    """Parse generator markdown into ReportLab flowables (best-effort)."""
    flow: list[Flowable] = []
    lines = (md or "").split("\n")
    i = 0
    bullets: list[ListItem] = []

    def _flush_bullets() -> None:
        nonlocal bullets
        if bullets:
            flow.append(
                ListFlowable(
                    bullets, bulletType="bullet", leftIndent=12,
                    bulletColor=_ACCENT, start="•",
                )
            )
            bullets = []

    while i < len(lines):
        raw = lines[i]
        line = raw.strip()

        if _is_table_line(line):
            block: list[str] = []
            while i < len(lines) and _is_table_line(lines[i].strip()):
                if not _is_separator(lines[i]):
                    block.append(lines[i])
                i += 1
            _flush_bullets()
            rows = [_split_row(b) for b in block]
            if rows:
                flow.append(Spacer(1, 2 * mm))
                flow.append(_make_table(rows, styles))
                flow.append(Spacer(1, 3 * mm))
            continue

        if not line:
            _flush_bullets()
            i += 1
            continue

        if line == "---":
            _flush_bullets()
            flow.append(Spacer(1, 2 * mm))
            flow.append(HRFlowable(width="100%", color=_LINE, thickness=0.6))
            i += 1
            continue

        bullet_match = re.match(r"^([-*])\s+(.*)$", line)
        nested_match = re.match(r"^\s{2,}[-*]\s+(.*)$", raw)
        if nested_match:
            bullets.append(
                ListItem(
                    Paragraph("— " + _inline(nested_match.group(1)), styles["bullet"]),
                    leftIndent=24,
                )
            )
            i += 1
            continue
        if bullet_match:
            bullets.append(
                ListItem(Paragraph(_inline(bullet_match.group(2)), styles["bullet"]))
            )
            i += 1
            continue

        num_match = re.match(r"^\d+\.\s+(.*)$", line)
        if num_match:
            _flush_bullets()
            flow.append(Paragraph(_inline(line), styles["body"]))
            i += 1
            continue

        # Standalone bold line -> subheading.
        if re.fullmatch(r"\*\*.+\*\*", line):
            _flush_bullets()
            flow.append(Paragraph(_inline(line), styles["h3"]))
            i += 1
            continue

        _flush_bullets()
        flow.append(Paragraph(_inline(line), styles["body"]))
        i += 1

    _flush_bullets()
    return flow
