"""Confidence scoring for evidence-labeled analysis.

Turns the evidence-level mix, citation coverage, and retrieval quality into
numeric confidence — a per-claim base value, a per-section score, and an overall
0-100 score used for ``InvestmentRecommendation.confidence_score``.

All functions are pure and synchronous; they never raise on empty input.
"""

from __future__ import annotations

from typing import Optional, Sequence

from ...models.analysis import AnalysisSection, Claim, EvidenceLevel

# How much each epistemic status contributes to confidence (0-1).
EVIDENCE_WEIGHTS: dict[EvidenceLevel, float] = {
    EvidenceLevel.verified_fact: 1.0,
    EvidenceLevel.reasonable_inference: 0.6,
    EvidenceLevel.open_assumption: 0.25,
}


def claim_base_confidence(level: EvidenceLevel) -> float:
    """Default confidence for a claim when the model did not supply one."""
    return EVIDENCE_WEIGHTS.get(level, 0.4)


def _citation_coverage(claims: Sequence[Claim]) -> float:
    """Fraction of claims that carry at least one citation."""
    if not claims:
        return 0.0
    cited = sum(1 for c in claims if c.citations)
    return cited / len(claims)


def section_confidence(claims: Sequence[Claim]) -> float:
    """Confidence for one section (0-1) from its claims' evidence mix + coverage.

    Blends the mean evidence weight (how well-grounded the claims are) with the
    citation coverage (how many claims actually point at a source).
    """
    if not claims:
        return 0.0
    mean_weight = sum(EVIDENCE_WEIGHTS.get(c.evidence_level, 0.4) for c in claims) / len(
        claims
    )
    coverage = _citation_coverage(claims)
    # Evidence quality dominates; coverage is a supporting signal.
    return round(0.7 * mean_weight + 0.3 * coverage, 4)


def overall_confidence(
    sections: Sequence[AnalysisSection],
    retrieval_scores: Optional[Sequence[float]] = None,
) -> float:
    """Overall confidence on a 0-100 scale for the whole analysis.

    Combines three signals:
    * the evidence-weighted quality of all claims across sections,
    * citation coverage across all claims,
    * the average retrieval relevance score (when available).
    """
    all_claims: list[Claim] = [c for s in sections for c in s.claims]
    if not all_claims:
        # Nothing substantiated — anchor low but non-zero if retrieval found matches.
        base = 0.15 if retrieval_scores else 0.0
        return round(base * 100.0, 1)

    mean_weight = sum(
        EVIDENCE_WEIGHTS.get(c.evidence_level, 0.4) for c in all_claims
    ) / len(all_claims)
    coverage = _citation_coverage(all_claims)

    if retrieval_scores:
        clamped = [max(0.0, min(1.0, float(s))) for s in retrieval_scores]
        retrieval = sum(clamped) / len(clamped) if clamped else 0.0
        score = 0.55 * mean_weight + 0.25 * coverage + 0.20 * retrieval
    else:
        score = 0.68 * mean_weight + 0.32 * coverage

    return round(max(0.0, min(1.0, score)) * 100.0, 1)
