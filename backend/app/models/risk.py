"""Risk analysis models.

Risk category taxonomy (13 categories per spec), severity levels, and the
evidence-backed ``RiskAssessment`` record. Every assessment must carry
supporting citations. Pydantic v2.
"""

from __future__ import annotations

from enum import Enum
from typing import Optional
from uuid import uuid4

from pydantic import BaseModel, Field

from .chunk import Citation


def _new_id() -> str:
    return uuid4().hex


class RiskCategory(str, Enum):
    """The 13 risk categories assessed during due diligence."""

    market = "market"
    financial = "financial"
    competitive = "competitive"
    operational = "operational"
    execution = "execution"
    regulatory = "regulatory"
    technology = "technology"
    cybersecurity = "cybersecurity"
    customer_concentration = "customer_concentration"
    supplier_concentration = "supplier_concentration"
    founder = "founder"
    talent = "talent"
    liquidity = "liquidity"


class RiskSeverity(str, Enum):
    """Severity classification for an identified risk."""

    low = "low"
    moderate = "moderate"
    high = "high"
    critical = "critical"

    @property
    def rank(self) -> int:
        """Numeric ordering for sorting/aggregation (higher = more severe)."""
        return {"low": 1, "moderate": 2, "high": 3, "critical": 4}[self.value]


class RiskAssessment(BaseModel):
    """A single evidence-backed risk finding."""

    id: str = Field(default_factory=_new_id)
    category: RiskCategory
    severity: RiskSeverity
    title: str
    rationale: str = Field(description="Why this is a risk, grounded in evidence.")
    evidence: list[Citation] = Field(
        default_factory=list, description="Citations supporting the assessment."
    )
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    mitigations: list[str] = Field(default_factory=list)
    likelihood: Optional[str] = Field(
        default=None, description="Optional qualitative likelihood label."
    )


class RiskProfile(BaseModel):
    """Aggregate risk picture across all categories."""

    assessments: list[RiskAssessment] = Field(default_factory=list)
    overall_severity: Optional[RiskSeverity] = None
    summary: Optional[str] = None

    def distribution(self) -> dict[str, int]:
        """Count of assessments by severity, for the risk dashboard."""
        counts: dict[str, int] = {s.value: 0 for s in RiskSeverity}
        for a in self.assessments:
            counts[a.severity.value] += 1
        return counts

    def by_category(self, category: RiskCategory) -> list[RiskAssessment]:
        return [a for a in self.assessments if a.category == category]
