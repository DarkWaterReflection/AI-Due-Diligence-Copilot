"""Missing-information detection models.

Categories of information a complete data room should contain, prioritized
gap items, and generated diligence questions. Pydantic v2.
"""

from __future__ import annotations

from enum import Enum
from typing import Optional
from uuid import uuid4

from pydantic import BaseModel, Field

from .risk import RiskCategory


def _new_id() -> str:
    return uuid4().hex


class MissingInfoCategory(str, Enum):
    """Kinds of information whose absence is flagged."""

    kpis = "kpis"
    financial_statements = "financial_statements"
    customer_metrics = "customer_metrics"
    legal_docs = "legal_docs"
    product_info = "product_info"
    market_validation = "market_validation"
    governance = "governance"
    team_info = "team_info"
    technology = "technology"
    competitive = "competitive"


class Priority(str, Enum):
    """Priority band for a gap or diligence request (P0 = blocker)."""

    p0 = "P0"
    p1 = "P1"
    p2 = "P2"
    p3 = "P3"


class MissingInfoItem(BaseModel):
    """A specific gap detected in the data room."""

    id: str = Field(default_factory=_new_id)
    category: MissingInfoCategory
    priority: Priority = Priority.p2
    title: str
    description: str
    rationale: Optional[str] = Field(
        default=None, description="Why this information matters for the decision."
    )
    related_risk: Optional[RiskCategory] = None


class DiligenceQuestion(BaseModel):
    """A follow-up question generated for the target/management."""

    id: str = Field(default_factory=_new_id)
    question: str
    category: MissingInfoCategory
    priority: Priority = Priority.p2
    rationale: Optional[str] = None
    related_item_id: Optional[str] = Field(
        default=None, description="MissingInfoItem this question addresses."
    )


class MissingInfoReport(BaseModel):
    """Aggregate output of the missing-information detector."""

    items: list[MissingInfoItem] = Field(default_factory=list)
    questions: list[DiligenceQuestion] = Field(default_factory=list)
    coverage_score: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Fraction of expected information present in the data room.",
    )
