"""Financial analysis models.

Metric taxonomy, individual metric records (with provenance), trend series and
the aggregate financial summary. Every metric carries a source ``Citation`` and
an ``extraction_method`` so results are auditable. Pydantic v2.
"""

from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field

from .chunk import Citation


class MetricName(str, Enum):
    """All financial metrics the copilot extracts or computes.

    Mirrors the metric list in the project spec.
    """

    revenue = "revenue"
    revenue_growth = "revenue_growth"
    gross_margin = "gross_margin"
    ebitda = "ebitda"
    burn_rate = "burn_rate"
    cash_runway = "cash_runway"
    cac = "cac"
    ltv = "ltv"
    ltv_cac_ratio = "ltv_cac_ratio"
    arr = "arr"
    mrr = "mrr"
    revenue_concentration = "revenue_concentration"
    customer_churn = "customer_churn"
    headcount_growth = "headcount_growth"
    capital_raised = "capital_raised"
    valuation = "valuation"
    funding_round = "funding_round"
    net_income = "net_income"
    cash_balance = "cash_balance"
    gross_profit = "gross_profit"
    operating_expenses = "operating_expenses"
    headcount = "headcount"


class MetricUnit(str, Enum):
    """Unit of measure for a metric value."""

    usd = "usd"
    usd_thousands = "usd_thousands"
    usd_millions = "usd_millions"
    percent = "percent"
    ratio = "ratio"
    months = "months"
    count = "count"
    unknown = "unknown"


class ExtractionMethod(str, Enum):
    """How a metric value was obtained."""

    extracted = "extracted"  # read verbatim from a source document
    computed = "computed"  # derived from other extracted metrics
    inferred = "inferred"  # estimated by the LLM with lower confidence


class FinancialMetric(BaseModel):
    """A single financial metric observation for a given period."""

    name: MetricName
    value: Optional[float] = Field(
        default=None, description="Numeric value; None when only qualitative."
    )
    display_value: Optional[str] = Field(
        default=None, description="Original textual value, e.g. '$1.2M'."
    )
    unit: MetricUnit = MetricUnit.unknown
    period: Optional[str] = Field(
        default=None, description="Period label, e.g. 'FY2023', 'Q1 2024', 'TTM'."
    )
    currency: str = "USD"
    source: Optional[Citation] = Field(
        default=None, description="Evidence for this value; required when extracted."
    )
    extraction_method: ExtractionMethod = ExtractionMethod.extracted
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    notes: Optional[str] = None


class FinancialTrend(BaseModel):
    """An ordered time series for a single metric across periods."""

    name: MetricName
    unit: MetricUnit = MetricUnit.unknown
    points: list[FinancialMetric] = Field(default_factory=list)
    cagr: Optional[float] = Field(
        default=None, description="Compound growth rate across the series (fraction)."
    )
    direction: Optional[str] = Field(
        default=None, description="'improving' | 'declining' | 'flat' | 'volatile'."
    )
    commentary: Optional[str] = None


class FinancialSummary(BaseModel):
    """Aggregate financial picture assembled by the financial analyzer."""

    metrics: list[FinancialMetric] = Field(default_factory=list)
    trends: list[FinancialTrend] = Field(default_factory=list)
    currency: str = "USD"
    as_of_period: Optional[str] = None
    highlights: list[str] = Field(default_factory=list)
    concerns: list[str] = Field(default_factory=list)

    def latest(self, name: MetricName) -> Optional[FinancialMetric]:
        """Return the most recently listed metric of ``name``, if present."""
        matches = [m for m in self.metrics if m.name == name]
        return matches[-1] if matches else None
