"""IC report generator.

Assembles the 13-section Investment Committee report from a completed
``FullAnalysis``. Narrative sections are mapped in from the LLM analysis
(keeping their citations and evidence-level labels); structured sections
(financials, risks, SWOT, gaps, recommendation, confidence, appendix) are
rendered from the corresponding models via :mod:`rendering`.

The generator never raises on missing/empty inputs — an absent section is
rendered with the standard "Not available" placeholder so the report is always
structurally complete and safe to export.
"""

from __future__ import annotations

from typing import Optional, Sequence

from ...models.analysis import FullAnalysis
from ...models.chunk import Citation
from ...models.report import (
    InvestmentReport,
    ReportSection,
    ReportSectionName,
)
from ..interfaces import LLMService, ReportGenerator
from . import rendering as R

# Narrative report sections and the analysis-section names that may feed them.
# Matching is case-insensitive: exact match wins, else first substring match.
_NARRATIVE_ALIASES: dict[ReportSectionName, list[str]] = {
    ReportSectionName.executive_summary: ["executive summary", "exec summary"],
    ReportSectionName.company_overview: [
        "company overview",
        "business overview",
        "business model assessment",
        "business model",
        "company profile",
        "investment highlights",
        "overview",
    ],
    ReportSectionName.financial_overview: [
        "financial overview",
        "financial analysis",
        "financial assessment",
        "financials",
    ],
    ReportSectionName.market_analysis: [
        "market analysis",
        "market opportunity",
        "market assessment",
        "competitive landscape",
        "competition",
        "market",
    ],
    ReportSectionName.customer_analysis: [
        "customer analysis",
        "customer assessment",
        "customers",
        "customer",
    ],
    ReportSectionName.technology_assessment: [
        "technology assessment",
        "technology & product",
        "product & technology",
        "technical assessment",
        "technology",
        "product",
    ],
}

_HEADINGS: dict[ReportSectionName, str] = {name: name.value for name in ReportSectionName}


class DefaultReportGenerator(ReportGenerator):
    """Composes an :class:`InvestmentReport` from a :class:`FullAnalysis`.

    ``llm`` is retained for future narrative polishing (e.g. synthesising an
    executive summary when none was produced upstream); assembly itself is
    deterministic and does not require a model call, so ``generate`` stays fast
    and testable offline.
    """

    def __init__(self, llm: Optional[LLMService] = None) -> None:
        self._llm = llm

    async def generate(
        self,
        analysis: FullAnalysis,
        company_name: Optional[str] = None,
    ) -> InvestmentReport:
        company = company_name or analysis.company_name
        sections: list[ReportSection] = []
        order = 1
        for name in ReportSectionName:
            content, citations = self._build_section(name, analysis)
            heading = _HEADINGS[name]
            sections.append(
                ReportSection(
                    name=name,
                    heading=heading,
                    content=content or R.NOT_AVAILABLE,
                    citations=R._dedupe_citations(citations),
                    order=order,
                )
            )
            order += 1

        confidence = None
        if analysis.recommendation is not None:
            confidence = analysis.recommendation.confidence_score

        title = "Investment Due Diligence Report"
        if company:
            title = f"Investment Due Diligence Report — {company}"

        return InvestmentReport(
            analysis_id=analysis.analysis_id,
            company_name=company,
            title=title,
            sections=sections,
            recommendation=analysis.recommendation,
            confidence_score=confidence,
        )

    # -- dispatch ------------------------------------------------------------

    def _build_section(
        self, name: ReportSectionName, analysis: FullAnalysis
    ) -> tuple[str, list[Citation]]:
        if name in _NARRATIVE_ALIASES:
            if name == ReportSectionName.financial_overview:
                return self._financial_overview(analysis)
            return self._narrative(name, analysis)
        if name == ReportSectionName.swot:
            return R.swot_block(analysis.swot), R.swot_citations(analysis.swot)
        if name == ReportSectionName.key_risks:
            return R.risk_block(analysis.risk_profile), R.risk_citations(
                analysis.risk_profile
            )
        if name == ReportSectionName.missing_information:
            return R.missing_info_block(analysis.missing_info), []
        if name == ReportSectionName.recommended_followup_questions:
            return R.questions_block(analysis.missing_info), []
        if name == ReportSectionName.investment_recommendation:
            rec = analysis.recommendation
            cites = list(rec.citations) if rec else []
            return R.recommendation_block(rec), cites
        if name == ReportSectionName.confidence_assessment:
            return self._confidence(analysis), []
        if name == ReportSectionName.appendix:
            return self._appendix(analysis), []
        return R.NOT_AVAILABLE, []

    # -- narrative mapping ---------------------------------------------------

    def _narrative(
        self, name: ReportSectionName, analysis: FullAnalysis
    ) -> tuple[str, list[Citation]]:
        section = self._match(name, analysis)
        if section is None:
            return R.NOT_AVAILABLE, []
        parts = [section.content.strip() if section.content else ""]
        claims = R.render_claims(section.claims)
        if claims:
            parts.append(claims)
        cites = list(section.citations)
        for c in section.claims:
            cites.extend(c.citations)
        block = R.sources_block(cites)
        if block:
            parts.append(block)
        content = "\n".join(p for p in parts if p).strip()
        return content or R.NOT_AVAILABLE, cites

    def _financial_overview(
        self, analysis: FullAnalysis
    ) -> tuple[str, list[Citation]]:
        parts: list[str] = []
        cites: list[Citation] = []

        narrative = self._match(ReportSectionName.financial_overview, analysis)
        if narrative is not None and narrative.content:
            parts.append(narrative.content.strip())
            cites.extend(narrative.citations)

        table = R.financial_block(analysis.financial_summary)
        if table and table != R.NOT_AVAILABLE:
            parts.append(table)
            cites.extend(R.financial_citations(analysis.financial_summary))
        elif not parts:
            parts.append(R.NOT_AVAILABLE)

        return "\n\n".join(parts).strip(), cites

    def _match(self, name: ReportSectionName, analysis: FullAnalysis):
        aliases = _NARRATIVE_ALIASES[name]
        available = [(s.name.lower().strip(), s) for s in analysis.sections]
        for alias in aliases:
            for lname, s in available:
                if lname == alias:
                    return s
        for alias in aliases:
            for lname, s in available:
                if alias in lname:
                    return s
        return None

    # -- confidence assessment ----------------------------------------------

    def _confidence(self, analysis: FullAnalysis) -> str:
        rec = analysis.recommendation
        parts: list[str] = []
        if rec is not None:
            parts.append(
                f"**Overall confidence:** {rec.confidence_score:.0f} / 100"
            )

        all_claims = [c for s in analysis.sections for c in s.claims]
        total = len(all_claims)
        cited = sum(1 for c in all_claims if c.citations)
        by_level: dict[str, int] = {}
        for c in all_claims:
            key = R.EVIDENCE_LABELS.get(c.evidence_level, "Open Assumption")
            by_level[key] = by_level.get(key, 0) + 1

        if total:
            coverage = cited / total * 100
            parts.append(
                f"**Evidence coverage:** {cited} of {total} analytical claims "
                f"({coverage:.0f}%) are backed by a source citation."
            )
            breakdown = ", ".join(f"{v} {k}" for k, v in by_level.items())
            parts.append(f"**Claim epistemics:** {breakdown}.")

        if analysis.missing_info and analysis.missing_info.coverage_score is not None:
            parts.append(
                "**Data-room coverage:** "
                f"{analysis.missing_info.coverage_score * 100:.0f}% of expected "
                "information present."
            )

        parts.append("")
        parts.append(
            "**Methodology.** Every conclusion in this report is traced to source "
            "evidence retrieved from the data room and labeled by epistemic status: "
            "_Verified Fact_ (directly supported by cited source text), _Reasonable "
            "Inference_ (defensibly derived from evidence), or _Open Assumption_ "
            "(asserted without direct support and requiring diligence). The overall "
            "confidence score weights evidence coverage, the balance of verified "
            "facts to open assumptions, retrieval quality, and the severity and "
            "number of unresolved information gaps flagged in the Missing "
            "Information section. Lower confidence should be read as a call for the "
            "follow-up items in this report, not necessarily as a negative signal."
        )
        return "\n".join(parts).strip()

    # -- appendix ------------------------------------------------------------

    def _appendix(self, analysis: FullAnalysis) -> str:
        citations = self._collect_all_citations(analysis)
        parts: list[str] = ["**Source Document Inventory**", ""]

        by_doc: dict[str, dict] = {}
        for c in citations:
            entry = by_doc.setdefault(
                c.document_id, {"name": c.document_name, "count": 0}
            )
            entry["count"] += 1
        if by_doc:
            parts.append("| # | Document | Cited passages |")
            parts.append("| --- | --- | --- |")
            for i, (_, entry) in enumerate(
                sorted(by_doc.items(), key=lambda kv: kv[1]["name"].lower()), start=1
            ):
                parts.append(f"| {i} | {R._esc(entry['name'])} | {entry['count']} |")
        else:
            parts.append(
                "_No source documents were cited — see Missing Information._"
            )

        parts.append("")
        parts.append("**Full Citation Index**")
        parts.append("")
        if citations:
            for i, c in enumerate(citations, start=1):
                snippet = R._esc(c.snippet)
                if len(snippet) > 240:
                    snippet = snippet[:237] + "..."
                suffix = f" — “{snippet}”" if snippet else ""
                parts.append(f"{i}. {c.label()}{suffix}")
        else:
            parts.append("_No citations recorded._")
        return "\n".join(parts).strip()

    def _collect_all_citations(self, analysis: FullAnalysis) -> list[Citation]:
        out: list[Citation] = []
        for s in analysis.sections:
            out.extend(s.citations)
            for c in s.claims:
                out.extend(c.citations)
        out.extend(R.swot_citations(analysis.swot))
        out.extend(R.financial_citations(analysis.financial_summary))
        out.extend(R.risk_citations(analysis.risk_profile))
        if analysis.recommendation is not None:
            out.extend(analysis.recommendation.citations)
        return R._dedupe_citations(out)


def create_report_generator(llm: Optional[LLMService] = None) -> ReportGenerator:
    """Factory for the default report generator (binding package contract)."""
    return DefaultReportGenerator(llm)
