"""Investment report models.

The 13-section Investment Committee report structure and export format enum.
The report is a presentation-layer projection of ``FullAnalysis``. Pydantic v2.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Optional
from uuid import uuid4

from pydantic import BaseModel, Field

from .analysis import InvestmentRecommendation
from .chunk import Citation


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _new_id() -> str:
    return uuid4().hex


class ReportSectionName(str, Enum):
    """The 13 canonical IC report sections, in order."""

    executive_summary = "Executive Summary"
    company_overview = "Company Overview"
    financial_overview = "Financial Overview"
    market_analysis = "Market Analysis"
    customer_analysis = "Customer Analysis"
    technology_assessment = "Technology Assessment"
    swot = "SWOT"
    key_risks = "Key Risks"
    missing_information = "Missing Information"
    recommended_followup_questions = "Recommended Follow-up Questions"
    investment_recommendation = "Investment Recommendation"
    confidence_assessment = "Confidence Assessment"
    appendix = "Appendix"


class ExportFormat(str, Enum):
    """Supported report export formats."""

    pdf = "pdf"
    markdown = "markdown"
    html = "html"


class ReportSection(BaseModel):
    """One rendered section of the investment report."""

    name: ReportSectionName
    heading: str
    content: str = Field(description="Rendered markdown/prose for the section.")
    citations: list[Citation] = Field(default_factory=list)
    order: int = 0


class InvestmentReport(BaseModel):
    """The full Investment Committee report."""

    report_id: str = Field(default_factory=_new_id)
    analysis_id: Optional[str] = None
    company_name: Optional[str] = None
    title: str = "Investment Due Diligence Report"
    generated_at: datetime = Field(default_factory=_utcnow)
    sections: list[ReportSection] = Field(default_factory=list)
    recommendation: Optional[InvestmentRecommendation] = None
    confidence_score: Optional[float] = Field(default=None, ge=0.0, le=100.0)

    def get_section(self, name: ReportSectionName) -> Optional[ReportSection]:
        for s in self.sections:
            if s.name == name:
                return s
        return None
