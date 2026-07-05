"""POST /analyze — run a full due-diligence analysis over a data room.

Orchestration:
  1. Load the session's parsed documents.
  2. Extract financial metrics + trends (FinancialAnalyzer).
  3. Assess risks and detect information gaps (RiskAnalyzer, MissingInfoDetector),
     concurrently.
  4. For each analysis section, retrieve section-specific context (RAG) and
     generate an evidence-labeled section (LLMService.generate_section),
     concurrently.
  5. Assemble a ``FullAnalysis``, generate the IC report, persist both.
"""

from __future__ import annotations

import asyncio
import time

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.container import Container, ServiceUnavailableError
from ...core.logging import get_logger
from ...core.observability import MetricsRegistry
from ...db import repository as repo
from ...models.analysis import AnalysisSection, FullAnalysis
from ...models.api import AnalyzeRequest, AnalyzeResponse, UsageStats
from ...models.chunk import RetrievalResult
from ..deps import container, db_session, metrics

router = APIRouter(tags=["analyze"])
logger = get_logger(__name__)

# Canonical analysis sections (per spec "LLM Analysis"). Each becomes an
# evidence-labeled ``AnalysisSection`` grounded in section-specific retrieval.
ANALYSIS_SECTIONS: tuple[str, ...] = (
    "Executive Summary",
    "Business Overview",
    "Investment Highlights",
    "Business Model Assessment",
    "Market Opportunity",
    "Competitive Landscape",
    "Customer Analysis",
    "Technology Assessment",
    "Financial Analysis",
    "Risk Assessment",
    "Open Questions",
    "Investment Recommendation",
)


def _accumulate(total: UsageStats, add: UsageStats) -> None:
    total.input_tokens += add.input_tokens
    total.output_tokens += add.output_tokens
    total.total_tokens += add.total_tokens or (add.input_tokens + add.output_tokens)
    total.estimated_cost_usd += add.estimated_cost_usd
    total.latency_ms += add.latency_ms


@router.post("/analyze", response_model=AnalyzeResponse)
async def analyze(
    request: AnalyzeRequest,
    db: AsyncSession = Depends(db_session),
    box: Container = Depends(container),
    obs: MetricsRegistry = Depends(metrics),
) -> AnalyzeResponse:
    if not request.session_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="session_id is required."
        )

    documents = await repo.get_documents(db, request.session_id)
    if not documents:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No documents found for this session. Upload documents first.",
        )

    try:
        financial = box.financial()
        risk = box.risk()
        missing = box.missing_info()
        rag = box.rag()
        llm = box.llm()
        report_gen = box.report_generator()
    except ServiceUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc

    usage_total = UsageStats(model=box.settings.anthropic_model)
    proc_start = time.perf_counter()

    # --- Financial (needed by risk + missing-info) ---------------------------
    try:
        summary = await financial.extract_metrics(documents)
        summary = financial.analyze_trends(summary)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Financial analysis failed")
        raise HTTPException(status_code=502, detail=f"Financial analysis error: {exc}")

    # --- Risk + missing info (independent, run concurrently) -----------------
    risk_task = asyncio.create_task(risk.assess(documents, summary))
    missing_task = asyncio.create_task(missing.detect(documents, summary))
    risk_profile, missing_report = await _gather_pair(risk_task, missing_task)

    if risk_profile is not None:
        obs.record_risk_distribution(risk_profile.distribution())
    if missing_report is not None and missing_report.coverage_score is not None:
        obs.record_evidence_coverage(missing_report.coverage_score)

    # --- Section generation (concurrent) -------------------------------------
    focus = ", ".join(request.focus_areas) if request.focus_areas else None
    section_results = await asyncio.gather(
        *[
            _build_section(rag, llm, obs, request.session_id, name, focus)
            for name in ANALYSIS_SECTIONS
        ],
        return_exceptions=True,
    )
    sections: list[AnalysisSection] = []
    for name, outcome in zip(ANALYSIS_SECTIONS, section_results):
        if isinstance(outcome, Exception):
            logger.warning("Section '%s' failed: %s", name, outcome)
            sections.append(
                AnalysisSection(name=name, content=f"_Section unavailable: {outcome}_")
            )
            continue
        section, usage = outcome
        sections.append(section)
        _accumulate(usage_total, usage)
        obs.record_llm(usage)

    analysis = FullAnalysis(
        company_name=request.company_name,
        sections=sections,
        financial_summary=summary,
        risk_profile=risk_profile,
        missing_info=missing_report,
    )

    # --- Report generation + persistence -------------------------------------
    try:
        report = await report_gen.generate(analysis, request.company_name)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Report generation failed")
        raise HTTPException(status_code=502, detail=f"Report generation error: {exc}")

    if report.recommendation is None and analysis.recommendation is not None:
        report.recommendation = analysis.recommendation
    if analysis.recommendation is None and report.recommendation is not None:
        analysis.recommendation = report.recommendation
    if report.confidence_score is not None:
        obs.record_confidence(report.confidence_score)
    elif analysis.recommendation is not None:
        obs.record_confidence(analysis.recommendation.confidence_score)

    await repo.save_analysis(db, request.session_id, analysis)
    await repo.save_report(db, report, request.session_id)

    obs.record_processing((time.perf_counter() - proc_start) * 1000.0)

    return AnalyzeResponse(
        session_id=request.session_id,
        analysis=analysis,
        report_id=report.report_id,
        usage=usage_total,
    )


async def _gather_pair(risk_task, missing_task):
    """Await risk + missing-info tasks, tolerating individual failures."""
    results = await asyncio.gather(risk_task, missing_task, return_exceptions=True)
    risk_profile = results[0] if not isinstance(results[0], Exception) else None
    missing_report = results[1] if not isinstance(results[1], Exception) else None
    if isinstance(results[0], Exception):
        logger.warning("Risk assessment failed: %s", results[0])
    if isinstance(results[1], Exception):
        logger.warning("Missing-info detection failed: %s", results[1])
    return risk_profile, missing_report


async def _build_section(
    rag,
    llm,
    obs: MetricsRegistry,
    session_id: str,
    name: str,
    focus: str | None,
) -> tuple[AnalysisSection, UsageStats]:
    """Retrieve context for one section and generate it."""
    query = f"{name}" + (f" — focus on {focus}" if focus else "")
    started = time.perf_counter()
    context: list[RetrievalResult] = await rag.hybrid_search(query, session_id, top_k=8)
    obs.record_retrieval((time.perf_counter() - started) * 1000.0)
    instructions = (
        f"Emphasize: {focus}." if focus else None
    )
    return await llm.generate_section(name, context, instructions)
