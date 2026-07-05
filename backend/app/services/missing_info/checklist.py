"""Expected-artifact checklist for a complete data room.

Declares what a diligence-ready data room *should* contain, split into two
diffable populations:

- :data:`DOCUMENT_CHECKLIST` — expected document ecologies keyed to the
  ``DocumentType`` taxonomy (financial-statements trio, cap table, legal docs,
  customer metrics, market validation, governance, product, technology).
- :data:`METRIC_CHECKLIST` — expected financial KPIs keyed to ``MetricName``;
  their absence from a ``FinancialSummary`` is a KPI gap.

The detector diffs these against what was actually ingested/extracted. Each
entry carries a priority band, a why-it-matters rationale and the risk it maps
to, so a gap can be traced straight to the decision it blocks.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ...models.document import DocumentType
from ...models.financial import MetricName
from ...models.missing_info import MissingInfoCategory, Priority
from ...models.risk import RiskCategory


@dataclass(frozen=True)
class DocumentExpectation:
    """An expected document ecology and why it matters."""

    key: str
    title: str
    category: MissingInfoCategory
    priority: Priority
    # Any one of these DocumentTypes present satisfies the expectation.
    satisfied_by: frozenset[DocumentType]
    rationale: str
    related_risk: RiskCategory | None = None
    question: str = ""


@dataclass(frozen=True)
class MetricExpectation:
    """An expected financial KPI and why it matters."""

    metric: MetricName
    title: str
    priority: Priority
    rationale: str
    related_risk: RiskCategory | None = None
    question: str = ""
    # Any one of these satisfies the expectation (e.g. ARR *or* MRR).
    alternatives: frozenset[MetricName] = field(default_factory=frozenset)


DOCUMENT_CHECKLIST: tuple[DocumentExpectation, ...] = (
    DocumentExpectation(
        key="income_statement",
        title="Income statement (P&L)",
        category=MissingInfoCategory.financial_statements,
        priority=Priority.p0,
        satisfied_by=frozenset({DocumentType.income_statement}),
        rationale=(
            "The income statement is the primary source for revenue, margin and "
            "profitability analysis; without it the financial thesis cannot be "
            "underwritten."
        ),
        related_risk=RiskCategory.financial,
        question="Please provide audited or management income statements for the last 3 fiscal years and the latest interim period.",
    ),
    DocumentExpectation(
        key="balance_sheet",
        title="Balance sheet",
        category=MissingInfoCategory.financial_statements,
        priority=Priority.p1,
        satisfied_by=frozenset({DocumentType.balance_sheet}),
        rationale=(
            "The balance sheet reveals cash position, liabilities and working "
            "capital needed to assess liquidity and solvency."
        ),
        related_risk=RiskCategory.liquidity,
        question="Please provide balance sheets for the last 3 fiscal years and the most recent month-end.",
    ),
    DocumentExpectation(
        key="cash_flow",
        title="Cash flow statement",
        category=MissingInfoCategory.financial_statements,
        priority=Priority.p1,
        satisfied_by=frozenset({DocumentType.cash_flow}),
        rationale=(
            "Cash flow statements confirm burn rate and runway independently of "
            "accrual earnings, and are essential to validate financing needs."
        ),
        related_risk=RiskCategory.liquidity,
        question="Please provide statements of cash flows for the last 3 fiscal years and a monthly cash flow / burn schedule.",
    ),
    DocumentExpectation(
        key="cap_table",
        title="Capitalization table",
        category=MissingInfoCategory.governance,
        priority=Priority.p1,
        satisfied_by=frozenset({DocumentType.cap_table}),
        rationale=(
            "The cap table is required to understand ownership, dilution, option "
            "pool, preferences and the economics of a new investment."
        ),
        related_risk=RiskCategory.founder,
        question="Please provide a fully-diluted capitalization table including option pool, SAFEs/notes and liquidation preferences.",
    ),
    DocumentExpectation(
        key="legal_docs",
        title="Legal & commercial agreements",
        category=MissingInfoCategory.legal_docs,
        priority=Priority.p1,
        satisfied_by=frozenset(
            {DocumentType.legal, DocumentType.commercial_agreement}
        ),
        rationale=(
            "Incorporation, IP assignment, key customer/supplier contracts and "
            "any litigation drive legal and regulatory risk assessment."
        ),
        related_risk=RiskCategory.regulatory,
        question="Please provide corporate formation documents, IP assignments, material customer/supplier contracts and any litigation history.",
    ),
    DocumentExpectation(
        key="customer_metrics",
        title="Customer metrics & references",
        category=MissingInfoCategory.customer_metrics,
        priority=Priority.p1,
        satisfied_by=frozenset({DocumentType.customer_interview}),
        rationale=(
            "Customer interviews, retention cohorts and references validate "
            "product-market fit and revenue durability."
        ),
        related_risk=RiskCategory.customer_concentration,
        question="Please provide customer cohort retention data, logo churn, NPS and 3-5 customer references.",
    ),
    DocumentExpectation(
        key="market_validation",
        title="Market research / validation",
        category=MissingInfoCategory.market_validation,
        priority=Priority.p2,
        satisfied_by=frozenset({DocumentType.market_research}),
        rationale=(
            "Independent market sizing and competitive research test the growth "
            "thesis and TAM claims."
        ),
        related_risk=RiskCategory.market,
        question="Please provide third-party market research, TAM/SAM/SOM sizing methodology and competitive landscape analysis.",
    ),
    DocumentExpectation(
        key="product_info",
        title="Product documentation",
        category=MissingInfoCategory.product_info,
        priority=Priority.p2,
        satisfied_by=frozenset({DocumentType.product_doc}),
        rationale=(
            "Product documentation and roadmap substantiate the offering and its "
            "differentiation."
        ),
        related_risk=RiskCategory.execution,
        question="Please provide the product roadmap, feature documentation and a demo or product walkthrough.",
    ),
    DocumentExpectation(
        key="technology",
        title="Technology / architecture documentation",
        category=MissingInfoCategory.technology,
        priority=Priority.p2,
        satisfied_by=frozenset({DocumentType.technical_doc}),
        rationale=(
            "Architecture, security posture and scalability documentation assess "
            "technology and cybersecurity risk."
        ),
        related_risk=RiskCategory.technology,
        question="Please provide a technical architecture overview, security/compliance certifications (e.g. SOC 2) and scalability plan.",
    ),
    DocumentExpectation(
        key="governance",
        title="Governance materials (board decks)",
        category=MissingInfoCategory.governance,
        priority=Priority.p2,
        satisfied_by=frozenset({DocumentType.board_deck}),
        rationale=(
            "Board decks and minutes reveal governance quality, key decisions and "
            "how management reports to investors."
        ),
        related_risk=RiskCategory.operational,
        question="Please provide the last 3-4 board decks and minutes.",
    ),
    DocumentExpectation(
        key="pitch_deck",
        title="Company overview / pitch deck",
        category=MissingInfoCategory.market_validation,
        priority=Priority.p2,
        satisfied_by=frozenset({DocumentType.pitch_deck}),
        rationale=(
            "A pitch deck or overview frames the business model, team and vision "
            "and orients the rest of the diligence."
        ),
        related_risk=None,
        question="Please provide the current investor pitch deck or company overview.",
    ),
)


METRIC_CHECKLIST: tuple[MetricExpectation, ...] = (
    MetricExpectation(
        metric=MetricName.revenue,
        title="Revenue",
        priority=Priority.p0,
        rationale="Revenue is the anchor metric for scale, valuation and growth analysis.",
        related_risk=RiskCategory.financial,
        question="What is current revenue (annual and latest quarter), and how is it recognised?",
    ),
    MetricExpectation(
        metric=MetricName.revenue_growth,
        title="Revenue growth rate",
        priority=Priority.p1,
        rationale="Growth rate is central to the return thesis and valuation multiple.",
        related_risk=RiskCategory.market,
        question="What has year-over-year and month-over-month revenue growth been for the trailing 12-24 months?",
    ),
    MetricExpectation(
        metric=MetricName.gross_margin,
        title="Gross margin",
        priority=Priority.p1,
        rationale="Gross margin determines operating leverage and quality of revenue.",
        related_risk=RiskCategory.financial,
        question="What is gross margin by product line, and what are the main components of cost of revenue?",
    ),
    MetricExpectation(
        metric=MetricName.burn_rate,
        title="Burn rate",
        priority=Priority.p1,
        rationale="Net burn drives the financing timeline and dilution risk.",
        related_risk=RiskCategory.liquidity,
        question="What is current monthly net burn, and how is it trending?",
    ),
    MetricExpectation(
        metric=MetricName.cash_runway,
        title="Cash runway",
        priority=Priority.p1,
        rationale="Runway defines urgency of the raise and negotiating leverage.",
        related_risk=RiskCategory.liquidity,
        question="How many months of runway remain at current burn, and what is the next financing plan?",
    ),
    MetricExpectation(
        metric=MetricName.arr,
        title="Recurring revenue (ARR/MRR)",
        priority=Priority.p2,
        rationale="Recurring revenue quantifies predictability of the revenue base.",
        related_risk=RiskCategory.financial,
        question="What are current ARR and MRR, and what portion of revenue is recurring vs one-off?",
        alternatives=frozenset({MetricName.mrr}),
    ),
    MetricExpectation(
        metric=MetricName.customer_churn,
        title="Customer churn / retention",
        priority=Priority.p2,
        rationale="Churn tests product-market fit and the sustainability of growth.",
        related_risk=RiskCategory.customer_concentration,
        question="What are gross and net revenue retention, and logo churn, by cohort?",
    ),
    MetricExpectation(
        metric=MetricName.revenue_concentration,
        title="Revenue concentration",
        priority=Priority.p2,
        rationale="Concentration exposes revenue to the loss of a single account.",
        related_risk=RiskCategory.customer_concentration,
        question="What share of revenue comes from the top 1, 5 and 10 customers?",
    ),
    MetricExpectation(
        metric=MetricName.cac,
        title="Customer acquisition cost (CAC)",
        priority=Priority.p2,
        rationale="CAC with LTV establishes the efficiency of go-to-market spend.",
        related_risk=RiskCategory.financial,
        question="What is blended and paid CAC, and CAC payback period?",
        alternatives=frozenset({MetricName.ltv_cac_ratio}),
    ),
    MetricExpectation(
        metric=MetricName.ltv,
        title="Customer lifetime value (LTV)",
        priority=Priority.p3,
        rationale="LTV frames unit economics and long-run profitability.",
        related_risk=RiskCategory.financial,
        question="How is LTV calculated, and what is the resulting LTV/CAC ratio?",
        alternatives=frozenset({MetricName.ltv_cac_ratio}),
    ),
    MetricExpectation(
        metric=MetricName.headcount,
        title="Headcount",
        priority=Priority.p3,
        rationale="Headcount and its growth contextualise burn and execution capacity.",
        related_risk=RiskCategory.talent,
        question="What is current headcount by function, and the hiring plan for the next 12 months?",
        alternatives=frozenset({MetricName.headcount_growth}),
    ),
)


__all__ = [
    "DocumentExpectation",
    "MetricExpectation",
    "DOCUMENT_CHECKLIST",
    "METRIC_CHECKLIST",
]
