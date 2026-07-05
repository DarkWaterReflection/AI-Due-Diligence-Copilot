"""Markdown rendering helpers for the IC report.

Pure functions that turn the structured analysis models (financials, risks,
SWOT, missing information, recommendation) into clean IC-memo markdown. These
are consumed by :mod:`generator` and never raise on empty/missing input — an
absent section renders the standard placeholder so the report is always whole.
"""

from __future__ import annotations

from typing import Optional, Sequence

from ...models.analysis import (
    Claim,
    EvidenceLevel,
    InvestmentRecommendation,
    SWOT,
    Verdict,
)
from ...models.chunk import Citation
from ...models.financial import (
    FinancialSummary,
    FinancialTrend,
    MetricName,
    MetricUnit,
)
from ...models.missing_info import MissingInfoReport, Priority
from ...models.risk import RiskProfile, RiskSeverity

# Standard placeholder rendered whenever a section has no material to show.
NOT_AVAILABLE = "_Not available — see the Missing Information section._"

EVIDENCE_LABELS: dict[EvidenceLevel, str] = {
    EvidenceLevel.verified_fact: "Verified Fact",
    EvidenceLevel.reasonable_inference: "Reasonable Inference",
    EvidenceLevel.open_assumption: "Open Assumption",
}

SEVERITY_LABELS: dict[RiskSeverity, str] = {
    RiskSeverity.low: "Low",
    RiskSeverity.moderate: "Moderate",
    RiskSeverity.high: "High",
    RiskSeverity.critical: "Critical",
}

_VERDICT_LABELS: dict[Verdict, str] = {
    Verdict.strong_yes: "Strong Yes — Proceed",
    Verdict.yes: "Yes — Proceed",
    Verdict.conditional: "Conditional — Proceed with conditions",
    Verdict.no: "No — Pass",
    Verdict.strong_no: "Strong No — Pass",
}

_PRIORITY_RANK: dict[str, int] = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}


# --- small utilities --------------------------------------------------------


def verdict_label(verdict: Verdict) -> str:
    return _VERDICT_LABELS.get(verdict, verdict.value.replace("_", " ").title())


def _esc(text: Optional[str]) -> str:
    """Escape a value for safe inclusion inside a markdown table cell."""
    if not text:
        return ""
    return str(text).replace("|", "\\|").replace("\n", " ").strip()


def _dedupe_citations(citations: Sequence[Citation]) -> list[Citation]:
    seen: set[tuple] = set()
    out: list[Citation] = []
    for c in citations:
        key = (c.document_id, c.page, c.slide, c.chunk_id, (c.snippet or "")[:80])
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out


def inline_citations(citations: Sequence[Citation]) -> str:
    """Compact inline citation string, e.g. ``deck.pdf p.4; model.xlsx``."""
    labels = [c.label() for c in _dedupe_citations(citations)]
    return "; ".join(labels)


def sources_block(citations: Sequence[Citation]) -> str:
    """Render a ``Sources`` footnote list for a section, or empty string."""
    unique = _dedupe_citations(citations)
    if not unique:
        return ""
    lines = ["", "**Sources**", ""]
    for c in unique:
        snippet = _esc(c.snippet)
        if len(snippet) > 200:
            snippet = snippet[:197] + "..."
        suffix = f" — “{snippet}”" if snippet else ""
        lines.append(f"- {c.label()}{suffix}")
    return "\n".join(lines)


def render_claims(claims: Sequence[Claim]) -> str:
    """Evidence-labeled claim list. Every claim keeps its evidence badge."""
    if not claims:
        return ""
    lines = ["", "**Evidence-labeled claims**", ""]
    for c in claims:
        label = EVIDENCE_LABELS.get(c.evidence_level, "Open Assumption")
        cites = inline_citations(c.citations)
        suffix = f" ({cites})" if cites else ""
        lines.append(f"- [{label}] {c.statement.strip()}{suffix}")
    return "\n".join(lines)


# --- financial --------------------------------------------------------------


def _fmt_value(
    value: Optional[float], unit: MetricUnit, currency: str, display: Optional[str]
) -> str:
    if display:
        return display
    if value is None:
        return "n/a"
    if unit == MetricUnit.percent:
        return f"{value:.1f}%"
    if unit == MetricUnit.ratio:
        return f"{value:.2f}x"
    if unit == MetricUnit.months:
        return f"{value:.1f} mo"
    if unit == MetricUnit.count:
        return f"{value:,.0f}"
    if unit == MetricUnit.usd_millions:
        return f"${value:,.1f}M"
    if unit == MetricUnit.usd_thousands:
        return f"${value:,.1f}K"
    if unit == MetricUnit.usd:
        return f"${value:,.0f}"
    return f"{value:,.2f}"


def _fmt_cagr(trend: FinancialTrend) -> str:
    if trend.cagr is None:
        return ""
    return f"{trend.cagr * 100:.1f}%"


def financial_block(summary: Optional[FinancialSummary]) -> str:
    if summary is None or (not summary.metrics and not summary.trends):
        return NOT_AVAILABLE
    parts: list[str] = []
    if summary.as_of_period:
        parts.append(f"_As of {summary.as_of_period} · reporting currency "
                     f"{summary.currency}._")

    if summary.metrics:
        parts.append("")
        parts.append("| Metric | Value | Period | Method | Confidence |")
        parts.append("| --- | --- | --- | --- | --- |")
        for m in summary.metrics:
            name = m.name.value.replace("_", " ").title()
            value = _fmt_value(m.value, m.unit, m.currency, m.display_value)
            period = _esc(m.period) or "—"
            method = m.extraction_method.value
            conf = f"{m.confidence * 100:.0f}%"
            parts.append(
                f"| {name} | {_esc(value)} | {period} | {method} | {conf} |"
            )

    if summary.trends:
        parts.append("")
        parts.append("**Trends**")
        parts.append("")
        parts.append("| Metric | Direction | CAGR | Commentary |")
        parts.append("| --- | --- | --- | --- |")
        for t in summary.trends:
            name = t.name.value.replace("_", " ").title()
            direction = _esc(t.direction) or "—"
            cagr = _fmt_cagr(t) or "—"
            commentary = _esc(t.commentary) or ""
            parts.append(f"| {name} | {direction} | {cagr} | {commentary} |")

    if summary.highlights:
        parts.append("")
        parts.append("**Highlights**")
        parts.append("")
        parts.extend(f"- {_esc(h)}" for h in summary.highlights)

    if summary.concerns:
        parts.append("")
        parts.append("**Concerns**")
        parts.append("")
        parts.extend(f"- {_esc(c)}" for c in summary.concerns)

    # Metric-level provenance citations.
    cites = [m.source for m in summary.metrics if m.source is not None]
    block = sources_block(cites)
    if block:
        parts.append(block)
    return "\n".join(parts).strip()


def financial_citations(summary: Optional[FinancialSummary]) -> list[Citation]:
    if summary is None:
        return []
    return [m.source for m in summary.metrics if m.source is not None]


# --- risk -------------------------------------------------------------------


def risk_block(profile: Optional[RiskProfile]) -> str:
    if profile is None or not profile.assessments:
        return NOT_AVAILABLE
    parts: list[str] = []
    if profile.overall_severity is not None:
        parts.append(
            f"**Overall risk level:** {SEVERITY_LABELS[profile.overall_severity]}"
        )
    dist = profile.distribution()
    parts.append(
        "**Distribution:** "
        + ", ".join(
            f"{SEVERITY_LABELS[s]} {dist[s.value]}" for s in RiskSeverity
        )
    )
    if profile.summary:
        parts.append("")
        parts.append(_esc(profile.summary))

    ordered = sorted(
        profile.assessments, key=lambda a: (a.severity.rank, a.confidence), reverse=True
    )
    parts.append("")
    parts.append("| Severity | Category | Risk | Likelihood | Confidence |")
    parts.append("| --- | --- | --- | --- | --- |")
    for a in ordered:
        sev = SEVERITY_LABELS[a.severity]
        cat = a.category.value.replace("_", " ").title()
        likelihood = _esc(a.likelihood) or "—"
        conf = f"{a.confidence * 100:.0f}%"
        parts.append(
            f"| {sev} | {cat} | {_esc(a.title)} | {likelihood} | {conf} |"
        )

    parts.append("")
    parts.append("**Detail**")
    for a in ordered:
        parts.append("")
        parts.append(f"- **{_esc(a.title)}** ({SEVERITY_LABELS[a.severity]})")
        if a.rationale:
            parts.append(f"  - Rationale: {_esc(a.rationale)}")
        if a.mitigations:
            parts.append(f"  - Mitigations: {'; '.join(_esc(m) for m in a.mitigations)}")
        cites = inline_citations(a.evidence)
        if cites:
            parts.append(f"  - Evidence: {cites}")
    return "\n".join(parts).strip()


def risk_citations(profile: Optional[RiskProfile]) -> list[Citation]:
    if profile is None:
        return []
    out: list[Citation] = []
    for a in profile.assessments:
        out.extend(a.evidence)
    return out


# --- SWOT -------------------------------------------------------------------


def swot_block(swot: Optional[SWOT]) -> str:
    if swot is None or not any(
        [swot.strengths, swot.weaknesses, swot.opportunities, swot.threats]
    ):
        return NOT_AVAILABLE
    groups = [
        ("Strengths", swot.strengths),
        ("Weaknesses", swot.weaknesses),
        ("Opportunities", swot.opportunities),
        ("Threats", swot.threats),
    ]
    parts: list[str] = []
    for title, items in groups:
        parts.append("")
        parts.append(f"**{title}**")
        parts.append("")
        if not items:
            parts.append("- _None identified._")
            continue
        for item in items:
            cites = inline_citations(item.citations)
            suffix = f" ({cites})" if cites else ""
            parts.append(f"- {_esc(item.text)}{suffix}")
    return "\n".join(parts).strip()


def swot_citations(swot: Optional[SWOT]) -> list[Citation]:
    if swot is None:
        return []
    out: list[Citation] = []
    for items in (swot.strengths, swot.weaknesses, swot.opportunities, swot.threats):
        for item in items:
            out.extend(item.citations)
    return out


# --- missing information & questions ----------------------------------------


def _priority_sort(priority: Priority) -> int:
    return _PRIORITY_RANK.get(priority.value, 9)


def missing_info_block(report: Optional[MissingInfoReport]) -> str:
    if report is None or not report.items:
        return "_No material information gaps detected._"
    parts: list[str] = []
    if report.coverage_score is not None:
        parts.append(
            f"**Data-room coverage:** {report.coverage_score * 100:.0f}% of "
            "expected information present."
        )
    parts.append("")
    parts.append("| Priority | Category | Gap | Why it matters |")
    parts.append("| --- | --- | --- | --- |")
    for item in sorted(report.items, key=lambda i: _priority_sort(i.priority)):
        cat = item.category.value.replace("_", " ").title()
        why = _esc(item.rationale or item.description)
        parts.append(
            f"| {item.priority.value} | {cat} | {_esc(item.title)} | {why} |"
        )
    return "\n".join(parts).strip()


def questions_block(report: Optional[MissingInfoReport]) -> str:
    if report is None or not report.questions:
        return "_No follow-up questions generated._"
    ordered = sorted(report.questions, key=lambda q: _priority_sort(q.priority))
    parts: list[str] = []
    current: Optional[str] = None
    for q in ordered:
        if q.priority.value != current:
            current = q.priority.value
            parts.append("")
            parts.append(f"**{current} — priority**")
            parts.append("")
        cat = q.category.value.replace("_", " ").title()
        line = f"- ({cat}) {_esc(q.question)}"
        if q.rationale:
            line += f" — {_esc(q.rationale)}"
        parts.append(line)
    return "\n".join(parts).strip()


# --- recommendation ---------------------------------------------------------


def recommendation_block(rec: Optional[InvestmentRecommendation]) -> str:
    if rec is None:
        return NOT_AVAILABLE
    parts = [
        f"**Verdict:** {verdict_label(rec.verdict)}",
        f"**Confidence:** {rec.confidence_score:.0f} / 100",
        "",
        _esc(rec.rationale) if rec.rationale else "",
    ]
    if rec.key_reasons:
        parts.append("")
        parts.append("**Key reasons**")
        parts.append("")
        parts.extend(f"- {_esc(r)}" for r in rec.key_reasons)
    if rec.conditions:
        parts.append("")
        parts.append("**Conditions**")
        parts.append("")
        parts.extend(f"- {_esc(c)}" for c in rec.conditions)
    block = sources_block(rec.citations)
    if block:
        parts.append(block)
    return "\n".join(p for p in parts if p is not None).strip()
