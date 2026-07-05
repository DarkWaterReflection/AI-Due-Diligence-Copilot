"""LLM analysis models.

Evidence-labeled claims, analysis sections, SWOT, the investment
recommendation, and the composed ``FullAnalysis`` that the report generator
consumes. The evidence-labeling scheme (verified fact / reasonable inference /
open assumption) is core to the product's explainability guarantee. Pydantic v2.
"""

from __future__ import annotations

from enum import Enum
from typing import Optional
from uuid import uuid4

from pydantic import BaseModel, Field

from .chunk import Citation
from .financial import FinancialSummary
from .missing_info import MissingInfoReport
from .risk import RiskProfile


def _new_id() -> str:
    return uuid4().hex


class EvidenceLevel(str, Enum):
    """Epistemic status of a claim."""

    verified_fact = "verified_fact"  # directly supported by cited source text
    reasonable_inference = "reasonable_inference"  # derived, defensible from evidence
    open_assumption = "open_assumption"  # asserted without direct support


class Claim(BaseModel):
    """An atomic assertion with its epistemic status and supporting evidence."""

    id: str = Field(default_factory=_new_id)
    statement: str
    evidence_level: EvidenceLevel
    citations: list[Citation] = Field(default_factory=list)
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)


class AnalysisSection(BaseModel):
    """A narrative section of the analysis, decomposed into claims."""

    name: str
    content: str = Field(description="Narrative prose, may contain inline citations.")
    claims: list[Claim] = Field(default_factory=list)
    citations: list[Citation] = Field(
        default_factory=list, description="All citations referenced in the section."
    )


class SWOTItem(BaseModel):
    """A single SWOT point with optional evidence."""

    text: str
    citations: list[Citation] = Field(default_factory=list)


class SWOT(BaseModel):
    """Strengths / Weaknesses / Opportunities / Threats analysis."""

    strengths: list[SWOTItem] = Field(default_factory=list)
    weaknesses: list[SWOTItem] = Field(default_factory=list)
    opportunities: list[SWOTItem] = Field(default_factory=list)
    threats: list[SWOTItem] = Field(default_factory=list)


class Verdict(str, Enum):
    """Investment recommendation verdict."""

    strong_yes = "strong_yes"
    yes = "yes"
    conditional = "conditional"
    no = "no"
    strong_no = "strong_no"


class InvestmentRecommendation(BaseModel):
    """The final recommendation with confidence and grounding."""

    verdict: Verdict
    confidence_score: float = Field(
        ge=0.0, le=100.0, description="Overall confidence, 0-100."
    )
    rationale: str
    key_reasons: list[str] = Field(default_factory=list)
    conditions: list[str] = Field(
        default_factory=list, description="Conditions attached to a 'conditional' verdict."
    )
    citations: list[Citation] = Field(default_factory=list)


class FullAnalysis(BaseModel):
    """Complete analysis payload assembled by the LLM reasoning layer."""

    analysis_id: str = Field(default_factory=_new_id)
    company_name: Optional[str] = None
    sections: list[AnalysisSection] = Field(default_factory=list)
    swot: Optional[SWOT] = None
    financial_summary: Optional[FinancialSummary] = None
    risk_profile: Optional[RiskProfile] = None
    missing_info: Optional[MissingInfoReport] = None
    recommendation: Optional[InvestmentRecommendation] = None

    def section(self, name: str) -> Optional[AnalysisSection]:
        for s in self.sections:
            if s.name == name:
                return s
        return None
