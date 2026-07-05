"""Evidence-backed risk assessor.

``LLMRiskAnalyzer`` implements the :class:`RiskAnalyzer` contract. For each of
the 13 :class:`RiskCategory` values it:

1. Pulls category-targeted context from the RAG service (a per-category query
   template, best-effort — the pipeline degrades gracefully when retrieval is
   unavailable).
2. Merges deterministic :mod:`signals` that fired for the category.
3. Asks the LLM for a strict-JSON severity + rationale judgement grounded in
   that context.
4. Assembles a :class:`RiskAssessment` and enforces the evidence rule: a finding
   with no supporting citation is downgraded to a flagged assumption (severity
   capped at Low, confidence discounted, rationale marked) so nothing
   unsubstantiated is presented as an established risk.

The class does not import from ``app.core``; it depends only on the shared model
layer and the two injected service interfaces.
"""

from __future__ import annotations

import asyncio
import json
import re
from typing import Optional, Sequence

from ...models.chunk import Citation, RetrievalResult
from ...models.document import ParsedDocument
from ...models.financial import FinancialSummary
from ...models.risk import (
    RiskAssessment,
    RiskCategory,
    RiskProfile,
    RiskSeverity,
)
from ..interfaces import LLMService, RAGService, RiskAnalyzer
from .signals import RiskSignal, detect_signals, signals_by_category

# Per-category retrieval query templates. Kept declarative for auditability.
QUERY_TEMPLATES: dict[RiskCategory, str] = {
    RiskCategory.market: (
        "market size TAM SAM growth rate demand trends headwinds "
        "total addressable market dynamics"
    ),
    RiskCategory.financial: (
        "revenue growth burn rate cash runway profitability gross margin "
        "losses EBITDA financial performance"
    ),
    RiskCategory.competitive: (
        "competitors competition differentiation moat market share "
        "incumbents competitive advantage"
    ),
    RiskCategory.operational: (
        "operations supply chain processes scalability capacity execution "
        "operational bottlenecks"
    ),
    RiskCategory.execution: (
        "roadmap milestones product delivery launch timeline execution "
        "track record delays"
    ),
    RiskCategory.regulatory: (
        "regulatory compliance licenses legal litigation GDPR HIPAA data "
        "privacy sanctions"
    ),
    RiskCategory.technology: (
        "technology architecture technical debt scalability infrastructure "
        "reliability platform"
    ),
    RiskCategory.cybersecurity: (
        "security data breach encryption vulnerabilities access controls "
        "SOC2 incident response"
    ),
    RiskCategory.customer_concentration: (
        "customer concentration top customers revenue by customer largest "
        "accounts churn retention"
    ),
    RiskCategory.supplier_concentration: (
        "suppliers vendors sole source supply chain dependency procurement "
        "single supplier"
    ),
    RiskCategory.founder: (
        "founders management team key person dependency leadership experience "
        "succession"
    ),
    RiskCategory.talent: (
        "hiring attrition turnover talent retention headcount key employees "
        "recruiting"
    ),
    RiskCategory.liquidity: (
        "cash balance runway financing working capital liquidity debt "
        "obligations fundraising"
    ),
}

_SYSTEM_PROMPT = (
    "You are a meticulous investment due-diligence risk analyst. You assess a "
    "single risk category using ONLY the evidence provided. You never invent "
    "facts. If the evidence does not support a material risk, you say so. You "
    "always reply with a single valid JSON object and nothing else."
)

# Severity discount applied to an LLM claim that carries no citation.
_MAX_CONTEXT_SNIPPETS = 8


class LLMRiskAnalyzer(RiskAnalyzer):
    """RAG + LLM risk analyzer with deterministic-signal fusion."""

    def __init__(self, llm: LLMService, rag: RAGService, top_k: int = 6) -> None:
        self._llm = llm
        self._rag = rag
        self._top_k = top_k

    async def assess(
        self,
        documents: Sequence[ParsedDocument],
        financials: Optional[FinancialSummary] = None,
    ) -> RiskProfile:
        signals = detect_signals(documents, financials)
        grouped = signals_by_category(signals)
        session_id = _discover_session_id(documents)

        tasks = [
            self._assess_category(cat, grouped.get(cat, []), session_id)
            for cat in RiskCategory
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        assessments: list[RiskAssessment] = []
        for cat, res in zip(RiskCategory, results):
            if isinstance(res, RiskAssessment):
                assessments.append(res)
            elif isinstance(res, Exception):
                # Never drop a category silently: fall back to signals only.
                assessments.append(
                    _fallback_assessment(cat, grouped.get(cat, []))
                )

        return _build_profile(assessments)

    # -- per-category assessment --------------------------------------------

    async def _assess_category(
        self,
        category: RiskCategory,
        signals: list[RiskSignal],
        session_id: Optional[str],
    ) -> RiskAssessment:
        context = await self._retrieve(category, session_id)
        prompt = _build_prompt(category, signals, context)

        parsed: Optional[dict] = None
        try:
            text, _usage = await self._llm.complete(
                prompt=prompt,
                system=_SYSTEM_PROMPT,
                max_tokens=700,
                temperature=0.1,
            )
            parsed = _parse_json_object(text)
        except Exception:
            parsed = None

        # Evidence pool = deterministic signal citations + retrieved citations.
        evidence = _collect_evidence(signals, context)

        if parsed is None:
            return _fallback_assessment(category, signals, evidence)

        return _assessment_from_llm(category, parsed, signals, evidence)

    async def _retrieve(
        self, category: RiskCategory, session_id: Optional[str]
    ) -> list[RetrievalResult]:
        if session_id is None:
            return []
        query = QUERY_TEMPLATES[category]
        try:
            return await self._rag.hybrid_search(
                query=query, session_id=session_id, top_k=self._top_k
            )
        except Exception:
            return []


# --- Prompt construction ----------------------------------------------------


def _build_prompt(
    category: RiskCategory,
    signals: list[RiskSignal],
    context: Sequence[RetrievalResult],
) -> str:
    lines: list[str] = []
    lines.append(f"RISK CATEGORY TO ASSESS: {category.value}")
    lines.append("")

    if signals:
        lines.append("DETERMINISTIC SIGNALS (rule-based, already evidenced):")
        for s in signals:
            lines.append(
                f"- [{s.severity.value}] {s.title}: {s.rationale}"
            )
        lines.append("")

    if context:
        lines.append("RETRIEVED EVIDENCE (cite by index e.g. [E1]):")
        for i, r in enumerate(context[:_MAX_CONTEXT_SNIPPETS], start=1):
            src = r.citation.label()
            snippet = re.sub(r"\s+", " ", r.chunk.text).strip()[:500]
            lines.append(f"[E{i}] ({src}) {snippet}")
        lines.append("")
    else:
        lines.append("RETRIEVED EVIDENCE: (none available)")
        lines.append("")

    lines.append(
        "Assess the severity of this risk category for the target company using "
        "only the signals and evidence above. Respond with ONLY this JSON:"
    )
    lines.append(
        json.dumps(
            {
                "has_material_risk": "boolean - true if a real, evidenced risk exists",
                "severity": "one of: low | moderate | high | critical",
                "title": "short risk title (<=90 chars)",
                "rationale": "2-4 sentences, grounded in the evidence above",
                "confidence": "number 0.0-1.0",
                "likelihood": "one of: unlikely | possible | likely | very likely",
                "mitigations": ["short mitigation", "..."],
                "evidence_indices": ["E1", "E2"],
            },
            indent=2,
        )
    )
    lines.append(
        "If the evidence does not support a material risk, set has_material_risk "
        "to false and severity to low."
    )
    return "\n".join(lines)


# --- LLM output -> RiskAssessment -------------------------------------------


def _assessment_from_llm(
    category: RiskCategory,
    parsed: dict,
    signals: list[RiskSignal],
    evidence: list[Citation],
) -> RiskAssessment:
    severity = _coerce_severity(parsed.get("severity"))
    has_material = _coerce_bool(parsed.get("has_material_risk"), default=bool(signals))
    title = _clean_str(parsed.get("title")) or _default_title(category, signals)
    rationale = _clean_str(parsed.get("rationale")) or _default_rationale(
        category, signals
    )
    confidence = _coerce_float(parsed.get("confidence"), default=0.5)
    likelihood = _clean_str(parsed.get("likelihood"))
    mitigations = _coerce_str_list(parsed.get("mitigations"))

    # Deterministic signals set a floor on severity: hard numeric facts should
    # not be argued away below their heuristic band.
    signal_floor = _max_signal_severity(signals)
    if signal_floor is not None and signal_floor.rank > severity.rank:
        severity = signal_floor
        has_material = True

    if not has_material and not signals:
        # Genuinely clean category — still evidence-anchored where possible.
        severity = RiskSeverity.low
        if not rationale:
            rationale = f"No material {category.value} risk identified in the available evidence."

    assessment = RiskAssessment(
        category=category,
        severity=severity,
        title=title,
        rationale=rationale,
        evidence=evidence,
        confidence=confidence,
        mitigations=mitigations,
        likelihood=likelihood,
    )
    return _enforce_evidence_rule(assessment)


def _fallback_assessment(
    category: RiskCategory,
    signals: list[RiskSignal],
    evidence: Optional[list[Citation]] = None,
) -> RiskAssessment:
    """Assessment built from deterministic signals only (LLM unavailable)."""
    if evidence is None:
        evidence = _collect_evidence(signals, [])
    severity = _max_signal_severity(signals) or RiskSeverity.low
    if signals:
        title = signals[0].title
        rationale = " ".join(s.rationale for s in signals)[:800]
        confidence = max((s.confidence for s in signals), default=0.4)
    else:
        title = f"No material {category.value} risk detected"
        rationale = (
            f"No deterministic {category.value} signal fired and LLM assessment "
            "was unavailable; treat as an open item rather than a cleared risk."
        )
        confidence = 0.3
    assessment = RiskAssessment(
        category=category,
        severity=severity,
        title=title,
        rationale=rationale,
        evidence=evidence,
        confidence=confidence,
    )
    return _enforce_evidence_rule(assessment)


def _enforce_evidence_rule(assessment: RiskAssessment) -> RiskAssessment:
    """Downgrade any evidence-free finding to a flagged assumption.

    Per the spec, every ``RiskAssessment`` must carry supporting evidence. A
    finding with no citation cannot stand as an established risk, so we cap its
    severity at Low, discount confidence, and mark the rationale as an
    unverified assumption. Low/no-risk findings are left as-is.
    """
    if assessment.evidence:
        return assessment
    if assessment.severity == RiskSeverity.low:
        return assessment  # nothing to downgrade
    if not assessment.rationale.startswith("[UNVERIFIED ASSUMPTION]"):
        assessment.rationale = (
            "[UNVERIFIED ASSUMPTION] " + assessment.rationale
        )
    assessment.severity = RiskSeverity.low
    assessment.confidence = min(assessment.confidence, 0.3)
    assessment.likelihood = assessment.likelihood or "unverified"
    if "Corroborate with source evidence before relying on this." not in assessment.mitigations:
        assessment.mitigations.append(
            "Corroborate with source evidence before relying on this."
        )
    return assessment


# --- Evidence + profile helpers ---------------------------------------------


def _collect_evidence(
    signals: Sequence[RiskSignal], context: Sequence[RetrievalResult]
) -> list[Citation]:
    evidence: list[Citation] = []
    seen: set[tuple[str, Optional[int], Optional[int]]] = set()

    def _add(c: Citation) -> None:
        key = (c.document_id, c.page, c.slide)
        if key not in seen:
            seen.add(key)
            evidence.append(c)

    for s in signals:
        for c in s.evidence:
            _add(c)
    for r in context:
        _add(r.citation)
    return evidence


def _build_profile(assessments: list[RiskAssessment]) -> RiskProfile:
    material = [a for a in assessments if a.severity.rank >= RiskSeverity.moderate.rank]
    overall = None
    if assessments:
        overall = max(assessments, key=lambda a: a.severity.rank).severity

    profile = RiskProfile(assessments=assessments, overall_severity=overall)
    dist = profile.distribution()
    top = sorted(material, key=lambda a: a.severity.rank, reverse=True)[:3]
    if top:
        headline = "; ".join(f"{a.category.value} ({a.severity.value})" for a in top)
        profile.summary = (
            f"{len(material)} material risk(s) identified across "
            f"{len(assessments)} categories. Distribution: "
            f"critical={dist['critical']}, high={dist['high']}, "
            f"moderate={dist['moderate']}, low={dist['low']}. "
            f"Top concerns: {headline}."
        )
    else:
        profile.summary = (
            f"No material risks identified across {len(assessments)} categories "
            "on the available evidence; residual items are low severity."
        )
    return profile


def _max_signal_severity(signals: Sequence[RiskSignal]) -> Optional[RiskSeverity]:
    if not signals:
        return None
    return max((s.severity for s in signals), key=lambda s: s.rank)


def _default_title(category: RiskCategory, signals: Sequence[RiskSignal]) -> str:
    if signals:
        return signals[0].title
    return f"{category.value.replace('_', ' ').title()} risk"


def _default_rationale(category: RiskCategory, signals: Sequence[RiskSignal]) -> str:
    if signals:
        return " ".join(s.rationale for s in signals)[:800]
    return f"Assessment of {category.value} risk based on available evidence."


# --- Robust coercion / JSON parsing -----------------------------------------


def _parse_json_object(text: str) -> Optional[dict]:
    """Best-effort extraction of a single JSON object from an LLM response."""
    if not text:
        return None
    stripped = text.strip()
    # Strip markdown code fences if present.
    if stripped.startswith("```"):
        stripped = re.sub(r"^```[a-zA-Z]*\n?", "", stripped)
        stripped = re.sub(r"\n?```$", "", stripped).strip()
    try:
        obj = json.loads(stripped)
        return obj if isinstance(obj, dict) else None
    except (json.JSONDecodeError, ValueError):
        pass
    # Fallback: grab the first balanced {...} span.
    start = stripped.find("{")
    if start == -1:
        return None
    depth = 0
    for i in range(start, len(stripped)):
        ch = stripped[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                candidate = stripped[start : i + 1]
                try:
                    obj = json.loads(candidate)
                    return obj if isinstance(obj, dict) else None
                except (json.JSONDecodeError, ValueError):
                    return None
    return None


def _coerce_severity(value: object) -> RiskSeverity:
    if isinstance(value, str):
        try:
            return RiskSeverity(value.strip().lower())
        except ValueError:
            pass
    return RiskSeverity.low


def _coerce_bool(value: object, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "yes", "1"}
    if isinstance(value, (int, float)):
        return bool(value)
    return default


def _coerce_float(value: object, default: float = 0.5) -> float:
    try:
        f = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return max(0.0, min(1.0, f))


def _coerce_str_list(value: object) -> list[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()][:6]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def _clean_str(value: object) -> Optional[str]:
    if isinstance(value, str):
        s = value.strip()
        return s or None
    return None


def _discover_session_id(documents: Sequence[ParsedDocument]) -> Optional[str]:
    """Recover the RAG session id from document metadata when the pipeline
    stashed it there (``metadata.extra['session_id']``). Returns None if not
    discoverable, in which case retrieval is skipped and the assessor relies on
    deterministic signals only.
    """
    for doc in documents:
        sid = doc.metadata.extra.get("session_id")
        if isinstance(sid, str) and sid:
            return sid
    return None


__all__ = ["LLMRiskAnalyzer", "QUERY_TEMPLATES"]
