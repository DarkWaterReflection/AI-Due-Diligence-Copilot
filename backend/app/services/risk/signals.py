"""Deterministic risk signals.

Rule-based detectors that convert hard facts in the data room into candidate
risk signals *before* any LLM reasoning. Two sources feed the detectors:

- ``FinancialSummary`` metrics (numeric thresholds: concentration, runway,
  margins, churn, unit economics, burn/liquidity).
- Parsed document text (keyword/pattern scans: key-person, regulatory,
  security, supplier concentration, competitive and other qualitative flags).

Each detector emits a :class:`RiskSignal` carrying a severity heuristic and the
``Citation`` evidence that triggered it. Signals are deliberately conservative:
they are *candidates* the LLM assessor later corroborates, escalates or
downgrades. Keyword signals get lower confidence than numeric ones because a
mention is not proof of a risk.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional, Sequence

from ...models.chunk import Citation
from ...models.document import ParsedDocument
from ...models.financial import (
    FinancialMetric,
    FinancialSummary,
    MetricName,
    MetricUnit,
)
from ...models.risk import RiskCategory, RiskSeverity

# --- Thresholds (documented so they are auditable) --------------------------

CONCENTRATION_MODERATE_PCT = 20.0
CONCENTRATION_HIGH_PCT = 40.0
CONCENTRATION_CRITICAL_PCT = 60.0

RUNWAY_MODERATE_MONTHS = 18.0
RUNWAY_HIGH_MONTHS = 12.0
RUNWAY_CRITICAL_MONTHS = 6.0

GROSS_MARGIN_THIN_PCT = 20.0  # below this = margin pressure
CHURN_MODERATE_PCT = 15.0  # annualised
CHURN_HIGH_PCT = 30.0

LTV_CAC_WEAK = 3.0  # below = unhealthy unit economics
LTV_CAC_UNPROFITABLE = 1.0  # below = burning on every customer

KEYWORD_CONFIDENCE = 0.45
NUMERIC_CONFIDENCE = 0.85


@dataclass
class RiskSignal:
    """A candidate risk produced by a deterministic rule."""

    category: RiskCategory
    title: str
    severity: RiskSeverity
    rationale: str
    evidence: list[Citation] = field(default_factory=list)
    confidence: float = KEYWORD_CONFIDENCE
    source: str = "deterministic"


# --- Document text index ----------------------------------------------------


class DocumentIndex:
    """Flat, searchable view over parsed document text for keyword scans."""

    def __init__(self, documents: Sequence[ParsedDocument]) -> None:
        # Each entry: (document, page, slide, section, text)
        self._entries: list[tuple[ParsedDocument, Optional[int], Optional[int], Optional[str], str]] = []
        for doc in documents:
            appended = False
            for el in doc.elements:
                text = el.text
                if not text and el.table is not None:
                    text = el.table.markdown or _table_text(el.table)
                if not text and el.image_caption:
                    text = el.image_caption
                if text and text.strip():
                    self._entries.append((doc, el.page, el.slide, el.section, text))
                    appended = True
            if not appended and doc.full_text:
                self._entries.append((doc, None, None, None, doc.full_text))

    def find(self, patterns: Sequence[str], max_hits: int = 3) -> list[Citation]:
        """Return up to ``max_hits`` citations whose text matches any pattern."""
        try:
            rx = re.compile("|".join(f"(?:{p})" for p in patterns), re.IGNORECASE)
        except re.error:
            return []
        hits: list[Citation] = []
        seen: set[tuple[str, Optional[int]]] = set()
        for doc, page, slide, section, text in self._entries:
            m = rx.search(text)
            if not m:
                continue
            key = (doc.metadata.document_id, page)
            if key in seen:
                continue
            seen.add(key)
            hits.append(
                Citation(
                    document_id=doc.metadata.document_id,
                    document_name=doc.metadata.filename,
                    page=page,
                    slide=slide,
                    section=section,
                    snippet=_snippet(text, m.start(), m.end()),
                )
            )
            if len(hits) >= max_hits:
                break
        return hits


def _table_text(table) -> str:
    parts = list(table.headers)
    for row in table.rows[:10]:
        parts.extend(row)
    return " | ".join(str(p) for p in parts if p)


def _snippet(text: str, start: int, end: int, window: int = 180) -> str:
    lo = max(0, start - window)
    hi = min(len(text), end + window)
    frag = text[lo:hi].strip()
    frag = re.sub(r"\s+", " ", frag)
    if lo > 0:
        frag = "…" + frag
    if hi < len(text):
        frag = frag + "…"
    return frag[:400]


# --- Numeric helpers --------------------------------------------------------


def _as_percent(metric: Optional[FinancialMetric]) -> Optional[float]:
    """Normalise a metric to a percentage (0-100 scale) when sensible."""
    if metric is None or metric.value is None:
        return None
    v = metric.value
    if metric.unit == MetricUnit.percent:
        return v
    if metric.unit == MetricUnit.ratio:
        return v * 100.0
    # Unknown unit: treat a small fraction as a proportion.
    if -1.5 <= v <= 1.5:
        return v * 100.0
    return v


def _months(metric: Optional[FinancialMetric]) -> Optional[float]:
    if metric is None or metric.value is None:
        return None
    return metric.value


def _cite_metric(metric: Optional[FinancialMetric]) -> list[Citation]:
    if metric is not None and metric.source is not None:
        return [metric.source]
    return []


# --- Financial signal detectors ---------------------------------------------


def _customer_concentration(fin: FinancialSummary) -> Optional[RiskSignal]:
    metric = fin.latest(MetricName.revenue_concentration)
    pct = _as_percent(metric)
    if pct is None:
        return None
    if pct >= CONCENTRATION_CRITICAL_PCT:
        sev = RiskSeverity.critical
    elif pct >= CONCENTRATION_HIGH_PCT:
        sev = RiskSeverity.high
    elif pct >= CONCENTRATION_MODERATE_PCT:
        sev = RiskSeverity.moderate
    else:
        return None
    return RiskSignal(
        category=RiskCategory.customer_concentration,
        title="Elevated customer/revenue concentration",
        severity=sev,
        rationale=(
            f"Revenue concentration of ~{pct:.0f}% exceeds the "
            f"{CONCENTRATION_MODERATE_PCT:.0f}% comfort threshold; loss of a top "
            "account would materially impair revenue."
        ),
        evidence=_cite_metric(metric),
        confidence=NUMERIC_CONFIDENCE,
    )


def _runway(fin: FinancialSummary) -> Optional[RiskSignal]:
    metric = fin.latest(MetricName.cash_runway)
    months = _months(metric)
    if months is None:
        # Derive from burn + cash if available.
        cash = fin.latest(MetricName.cash_balance)
        burn = fin.latest(MetricName.burn_rate)
        if cash and burn and cash.value and burn.value and burn.value > 0:
            months = cash.value / burn.value
            metric = burn
        else:
            return None
    if months <= RUNWAY_CRITICAL_MONTHS:
        sev = RiskSeverity.critical
    elif months <= RUNWAY_HIGH_MONTHS:
        sev = RiskSeverity.high
    elif months <= RUNWAY_MODERATE_MONTHS:
        sev = RiskSeverity.moderate
    else:
        return None
    return RiskSignal(
        category=RiskCategory.liquidity,
        title="Short cash runway",
        severity=sev,
        rationale=(
            f"Estimated cash runway of ~{months:.0f} months implies a near-term "
            "financing need; a raise on unfavourable terms or a funding gap is a "
            "live liquidity risk."
        ),
        evidence=_cite_metric(metric),
        confidence=NUMERIC_CONFIDENCE,
    )


def _gross_margin(fin: FinancialSummary) -> Optional[RiskSignal]:
    metric = fin.latest(MetricName.gross_margin)
    pct = _as_percent(metric)
    if pct is None:
        return None
    if pct < 0:
        sev = RiskSeverity.high
        rationale = (
            f"Negative gross margin (~{pct:.0f}%): the company loses money on unit "
            "delivery before overhead, undermining the path to profitability."
        )
    elif pct < GROSS_MARGIN_THIN_PCT:
        sev = RiskSeverity.moderate
        rationale = (
            f"Thin gross margin (~{pct:.0f}%) limits operating leverage and leaves "
            "little room to absorb pricing or cost shocks."
        )
    else:
        return None
    return RiskSignal(
        category=RiskCategory.financial,
        title="Weak gross margin",
        severity=sev,
        rationale=rationale,
        evidence=_cite_metric(metric),
        confidence=NUMERIC_CONFIDENCE,
    )


def _churn(fin: FinancialSummary) -> Optional[RiskSignal]:
    metric = fin.latest(MetricName.customer_churn)
    pct = _as_percent(metric)
    if pct is None:
        return None
    if pct >= CHURN_HIGH_PCT:
        sev = RiskSeverity.high
    elif pct >= CHURN_MODERATE_PCT:
        sev = RiskSeverity.moderate
    else:
        return None
    return RiskSignal(
        category=RiskCategory.customer_concentration,
        title="High customer churn",
        severity=sev,
        rationale=(
            f"Customer churn of ~{pct:.0f}% signals weak retention/product-market "
            "fit and inflates the customer acquisition required to grow."
        ),
        evidence=_cite_metric(metric),
        confidence=NUMERIC_CONFIDENCE,
    )


def _unit_economics(fin: FinancialSummary) -> Optional[RiskSignal]:
    metric = fin.latest(MetricName.ltv_cac_ratio)
    if metric is None or metric.value is None:
        # Try to compute from LTV / CAC.
        ltv = fin.latest(MetricName.ltv)
        cac = fin.latest(MetricName.cac)
        if ltv and cac and ltv.value and cac.value and cac.value > 0:
            ratio = ltv.value / cac.value
            metric = cac
        else:
            return None
    else:
        ratio = metric.value
    if ratio < LTV_CAC_UNPROFITABLE:
        sev = RiskSeverity.high
        rationale = (
            f"LTV/CAC of ~{ratio:.1f}x is below 1x: each acquired customer is "
            "value-destructive at current economics."
        )
    elif ratio < LTV_CAC_WEAK:
        sev = RiskSeverity.moderate
        rationale = (
            f"LTV/CAC of ~{ratio:.1f}x is below the 3x benchmark, indicating "
            "inefficient customer acquisition."
        )
    else:
        return None
    return RiskSignal(
        category=RiskCategory.financial,
        title="Unhealthy unit economics",
        severity=sev,
        rationale=rationale,
        evidence=_cite_metric(metric),
        confidence=NUMERIC_CONFIDENCE,
    )


def _ebitda(fin: FinancialSummary) -> Optional[RiskSignal]:
    metric = fin.latest(MetricName.ebitda)
    if metric is None or metric.value is None or metric.value >= 0:
        return None
    return RiskSignal(
        category=RiskCategory.financial,
        title="Negative EBITDA",
        severity=RiskSeverity.moderate,
        rationale=(
            "EBITDA is negative: the business is not yet operationally profitable "
            "and depends on external capital to fund operations."
        ),
        evidence=_cite_metric(metric),
        confidence=NUMERIC_CONFIDENCE,
    )


FINANCIAL_DETECTORS = (
    _customer_concentration,
    _runway,
    _gross_margin,
    _churn,
    _unit_economics,
    _ebitda,
)


# --- Keyword signal definitions ---------------------------------------------

# (category, title, severity, patterns, rationale)
_KEYWORD_RULES: tuple[tuple[RiskCategory, str, RiskSeverity, list[str], str], ...] = (
    (
        RiskCategory.founder,
        "Key-person / single-founder dependency",
        RiskSeverity.moderate,
        [r"single[- ]founder", r"sole[- ]founder", r"solo[- ]founder",
         r"key[- ]?person", r"key[- ]?man", r"founder[- ]dependent",
         r"one[- ]person"],
        "References to single-founder or key-person dependency indicate "
        "execution and continuity risk if that individual departs.",
    ),
    (
        RiskCategory.regulatory,
        "Regulatory / legal exposure",
        RiskSeverity.moderate,
        [r"\bregulat", r"\bcompliance\b", r"\blicens(e|ing)\b", r"\bGDPR\b",
         r"\bHIPAA\b", r"\bFDA\b", r"\bSEC\b", r"litigation", r"lawsuit",
         r"\bpenalt", r"\bsanction"],
        "Regulatory, licensing or litigation references point to compliance "
        "obligations or legal liabilities that could constrain the business.",
    ),
    (
        RiskCategory.cybersecurity,
        "Security / data-protection gap",
        RiskSeverity.high,
        [r"data breach", r"security breach", r"security incident",
         r"vulnerabilit", r"unencrypted", r"no encryption", r"ransomware",
         r"exposed (?:data|credential)"],
        "Mentions of breaches, vulnerabilities or weak data protection indicate "
        "cybersecurity exposure with financial and reputational impact.",
    ),
    (
        RiskCategory.supplier_concentration,
        "Supplier / vendor concentration",
        RiskSeverity.moderate,
        [r"single supplier", r"sole supplier", r"single vendor",
         r"sole[- ]source", r"key supplier", r"supplier concentration",
         r"dependen\w+ on (?:a|one|single)"],
        "Reliance on a sole or dominant supplier creates supply-chain fragility "
        "and pricing power exposure.",
    ),
    (
        RiskCategory.customer_concentration,
        "Customer concentration mention",
        RiskSeverity.moderate,
        [r"customer concentration", r"top customer", r"largest customer",
         r"single customer", r"one customer accounts", r"anchor customer"],
        "Language around a dominant customer suggests revenue concentration that "
        "should be quantified.",
    ),
    (
        RiskCategory.competitive,
        "Competitive pressure",
        RiskSeverity.moderate,
        [r"competitor", r"\bcompetition\b", r"competitive pressure",
         r"market leader", r"incumbent", r"well[- ]funded rival",
         r"price war"],
        "Competitive references indicate potential margin and market-share "
        "pressure requiring a durable moat.",
    ),
    (
        RiskCategory.talent,
        "Talent / retention risk",
        RiskSeverity.moderate,
        [r"attrition", r"turnover", r"talent shortage", r"unable to hire",
         r"hiring challeng", r"retention (?:issue|problem)", r"key (?:hire|employee)"],
        "Attrition or hiring-difficulty references point to execution risk from "
        "an inability to build or retain the team.",
    ),
    (
        RiskCategory.technology,
        "Technology / scalability risk",
        RiskSeverity.moderate,
        [r"technical debt", r"legacy system", r"scalability (?:issue|concern)",
         r"single point of failure", r"outage", r"downtime", r"unstable"],
        "Technical-debt, reliability or scalability references indicate the "
        "platform may struggle to support growth.",
    ),
    (
        RiskCategory.execution,
        "Execution / delivery risk",
        RiskSeverity.moderate,
        [r"delay(?:ed|s)?\b", r"missed (?:milestone|target|deadline)",
         r"behind schedule", r"roadmap slip", r"pivot(?:ed|ing)?\b",
         r"re[- ]?launch"],
        "Slippage or pivot references suggest execution risk against the plan.",
    ),
    (
        RiskCategory.market,
        "Market / demand risk",
        RiskSeverity.moderate,
        [r"declining market", r"shrinking market", r"market headwind",
         r"soft demand", r"macroeconomic", r"downturn", r"saturat"],
        "Market-headwind references indicate demand-side risk to the growth "
        "thesis.",
    ),
    (
        RiskCategory.operational,
        "Operational fragility",
        RiskSeverity.moderate,
        [r"manual process", r"operational bottleneck", r"supply chain",
         r"capacity constraint", r"fulfil?ment (?:issue|delay)"],
        "Operational-bottleneck references point to scaling and delivery risk in "
        "day-to-day operations.",
    ),
)


def _keyword_signals(index: DocumentIndex) -> list[RiskSignal]:
    signals: list[RiskSignal] = []
    for category, title, severity, patterns, rationale in _KEYWORD_RULES:
        citations = index.find(patterns, max_hits=3)
        if not citations:
            continue
        signals.append(
            RiskSignal(
                category=category,
                title=title,
                severity=severity,
                rationale=rationale,
                evidence=citations,
                confidence=KEYWORD_CONFIDENCE,
                source="keyword",
            )
        )
    return signals


# --- Public entry point -----------------------------------------------------


def detect_signals(
    documents: Sequence[ParsedDocument],
    financials: Optional[FinancialSummary] = None,
) -> list[RiskSignal]:
    """Run every deterministic detector and return the union of fired signals."""
    signals: list[RiskSignal] = []
    if financials is not None:
        for detector in FINANCIAL_DETECTORS:
            try:
                sig = detector(financials)
            except Exception:  # a bad metric must never break the pipeline
                sig = None
            if sig is not None:
                signals.append(sig)
    if documents:
        signals.extend(_keyword_signals(DocumentIndex(documents)))
    return signals


def signals_by_category(
    signals: Sequence[RiskSignal],
) -> dict[RiskCategory, list[RiskSignal]]:
    """Group signals by their risk category for the assessor."""
    grouped: dict[RiskCategory, list[RiskSignal]] = {}
    for sig in signals:
        grouped.setdefault(sig.category, []).append(sig)
    return grouped


__all__ = [
    "RiskSignal",
    "DocumentIndex",
    "detect_signals",
    "signals_by_category",
]
