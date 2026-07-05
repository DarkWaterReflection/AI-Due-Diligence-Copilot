"""Derived-metric computations and summary flagging.

Everything here is deterministic and cites the *input* metrics it was derived
from, so a computed figure remains auditable back to source evidence. All
functions tolerate missing/partial inputs and never raise on bad data.
"""

from __future__ import annotations

from typing import Optional

from ...models.document import ParsedDocument
from ...models.financial import (
    ExtractionMethod,
    FinancialMetric,
    FinancialSummary,
    MetricName,
    MetricUnit,
)
from .parsing import match_metric, parse_money, parse_percent, period_sort_key, years_between


def _series(metrics: list[FinancialMetric], name: MetricName) -> list[FinancialMetric]:
    """Return period-bearing numeric points for ``name``, chronologically."""
    pts = [
        m
        for m in metrics
        if m.name == name and m.value is not None and m.period
    ]
    return sorted(pts, key=lambda m: period_sort_key(m.period))


def _latest(metrics: list[FinancialMetric], name: MetricName) -> Optional[FinancialMetric]:
    pts = [m for m in metrics if m.name == name and m.value is not None]
    if not pts:
        return None
    dated = [m for m in pts if m.period]
    if dated:
        return sorted(dated, key=lambda m: period_sort_key(m.period))[-1]
    return pts[-1]


def _is_quarterly(period: Optional[str]) -> bool:
    return bool(period) and period.strip().upper().startswith("Q")


def compute_growth_rates(metrics: list[FinancialMetric]) -> list[FinancialMetric]:
    """Consecutive period-over-period growth for revenue and ARR/MRR series."""
    out: list[FinancialMetric] = []
    for name in (MetricName.revenue, MetricName.arr, MetricName.mrr):
        series = _series(metrics, name)
        for prev, cur in zip(series, series[1:]):
            if prev.value in (None, 0):
                continue
            pct = (cur.value - prev.value) / abs(prev.value) * 100.0
            kind = "QoQ" if _is_quarterly(cur.period) else "YoY"
            out.append(
                FinancialMetric(
                    name=MetricName.revenue_growth,
                    value=round(pct, 2),
                    display_value=f"{pct:+.1f}%",
                    unit=MetricUnit.percent,
                    period=cur.period,
                    currency=cur.currency,
                    source=cur.source,
                    extraction_method=ExtractionMethod.computed,
                    confidence=min(prev.confidence, cur.confidence),
                    notes=(
                        f"{kind} growth of {name.value} from {prev.display_value or prev.value} "
                        f"({prev.period}) to {cur.display_value or cur.value} ({cur.period})."
                    ),
                )
            )
    return out


def compute_cash_runway(metrics: list[FinancialMetric]) -> Optional[FinancialMetric]:
    """Runway (months) = cash balance / monthly burn, when both are known."""
    cash = _latest(metrics, MetricName.cash_balance)
    burn = _latest(metrics, MetricName.burn_rate)
    if not cash or not burn or not burn.value:
        return None
    burn_abs = abs(burn.value)
    if burn_abs == 0:
        return None
    months = cash.value / burn_abs
    return FinancialMetric(
        name=MetricName.cash_runway,
        value=round(months, 1),
        display_value=f"{months:.1f} months",
        unit=MetricUnit.months,
        period=cash.period or burn.period,
        currency=cash.currency,
        source=cash.source,
        extraction_method=ExtractionMethod.computed,
        confidence=min(cash.confidence, burn.confidence),
        notes=(
            f"cash balance {cash.display_value or cash.value} / monthly burn "
            f"{burn.display_value or burn.value}."
        ),
    )


def compute_ltv_cac(metrics: list[FinancialMetric]) -> Optional[FinancialMetric]:
    """LTV:CAC ratio from the latest LTV and CAC observations."""
    ltv = _latest(metrics, MetricName.ltv)
    cac = _latest(metrics, MetricName.cac)
    if not ltv or not cac or not cac.value:
        return None
    ratio = ltv.value / cac.value
    return FinancialMetric(
        name=MetricName.ltv_cac_ratio,
        value=round(ratio, 2),
        display_value=f"{ratio:.1f}x",
        unit=MetricUnit.ratio,
        period=ltv.period or cac.period,
        currency="USD",
        source=ltv.source,
        extraction_method=ExtractionMethod.computed,
        confidence=min(ltv.confidence, cac.confidence),
        notes=(
            f"LTV {ltv.display_value or ltv.value} / CAC {cac.display_value or cac.value}."
        ),
    )


def compute_churn_adjusted_growth(metrics: list[FinancialMetric]) -> Optional[FinancialMetric]:
    """Net growth = latest revenue growth minus latest churn (both percent)."""
    growth = _latest(metrics, MetricName.revenue_growth)
    churn = _latest(metrics, MetricName.customer_churn)
    if not growth or not churn or growth.value is None or churn.value is None:
        return None
    net = growth.value - abs(churn.value)
    return FinancialMetric(
        name=MetricName.revenue_growth,
        value=round(net, 2),
        display_value=f"{net:+.1f}% (churn-adjusted)",
        unit=MetricUnit.percent,
        period=growth.period,
        currency=growth.currency,
        source=growth.source,
        extraction_method=ExtractionMethod.computed,
        confidence=min(growth.confidence, churn.confidence) * 0.9,
        notes=(
            f"revenue growth {growth.value:+.1f}% less churn {abs(churn.value):.1f}%."
        ),
    )


def compute_revenue_concentration(
    documents,
    metrics: list[FinancialMetric],
) -> Optional[FinancialMetric]:
    """Top-customer share of revenue when a per-customer revenue table exists.

    Scans tables whose header/caption references customers and revenue, sums the
    numeric column and reports the largest single row as a percentage.
    """
    for doc in documents:
        for table in getattr(doc, "tables", []) or []:
            header_text = " ".join(table.headers).lower()
            caption = (table.caption or "").lower()
            looks_customer = (
                "customer" in header_text
                or "client" in header_text
                or "account" in header_text
                or "customer" in caption
            )
            looks_revenue = (
                "revenue" in header_text
                or "arr" in header_text
                or "$" in header_text
                or "revenue" in caption
                or "sales" in header_text
            )
            if not (looks_customer and looks_revenue):
                continue
            values: list[float] = []
            for row in table.rows:
                cell_val: Optional[float] = None
                for cell in row[1:] or row:
                    pv = parse_money(str(cell))
                    if pv is not None:
                        cell_val = pv.value
                        break
                if cell_val is not None and cell_val > 0:
                    values.append(cell_val)
            total = sum(values)
            if total <= 0 or len(values) < 2:
                continue
            top = max(values)
            pct = top / total * 100.0
            page = table.page
            from ...models.chunk import Citation

            cite = Citation(
                document_id=doc.metadata.document_id,
                document_name=doc.metadata.filename,
                page=page,
                section=table.caption,
                snippet=(table.markdown or table.caption or "customer revenue table")[:400],
            )
            return FinancialMetric(
                name=MetricName.revenue_concentration,
                value=round(pct, 1),
                display_value=f"{pct:.0f}% (top customer)",
                unit=MetricUnit.percent,
                source=cite,
                extraction_method=ExtractionMethod.computed,
                confidence=0.7,
                notes=(
                    f"largest of {len(values)} customer revenue lines is "
                    f"{pct:.0f}% of the {total:,.0f} total."
                ),
            )
    return None


def compute_derived(
    documents, metrics: list[FinancialMetric]
) -> list[FinancialMetric]:
    """Run every derived-metric computation and return the new metrics."""
    derived: list[FinancialMetric] = []
    growth = compute_growth_rates(metrics)
    derived.extend(growth)
    working = metrics + growth
    for fn in (compute_cash_runway, compute_ltv_cac):
        res = fn(working)
        if res is not None:
            derived.append(res)
    net = compute_churn_adjusted_growth(working)
    if net is not None:
        derived.append(net)
    conc = compute_revenue_concentration(documents, working)
    if conc is not None:
        derived.append(conc)
    return derived


def populate_flags(summary: FinancialSummary) -> None:
    """Fill ``highlights`` and ``concerns`` from the assembled metrics/trends."""
    metrics = summary.metrics

    runway = _latest(metrics, MetricName.cash_runway)
    if runway and runway.value is not None:
        if runway.value < 6:
            summary.concerns.append(
                f"Short cash runway (~{runway.value:.0f} months) — near-term financing risk."
            )
        elif runway.value >= 18:
            summary.highlights.append(
                f"Healthy cash runway (~{runway.value:.0f} months)."
            )

    ratio = _latest(metrics, MetricName.ltv_cac_ratio)
    if ratio and ratio.value is not None:
        if ratio.value < 1:
            summary.concerns.append(
                f"LTV:CAC below 1x ({ratio.value:.1f}x) — unit economics do not cover acquisition cost."
            )
        elif ratio.value >= 3:
            summary.highlights.append(f"Strong LTV:CAC of {ratio.value:.1f}x.")

    churn = _latest(metrics, MetricName.customer_churn)
    if churn and churn.value is not None and abs(churn.value) > 5:
        summary.concerns.append(
            f"Elevated customer churn ({abs(churn.value):.0f}%)."
        )

    margin = _latest(metrics, MetricName.gross_margin)
    if margin and margin.value is not None:
        if margin.value >= 70:
            summary.highlights.append(f"High gross margin ({margin.value:.0f}%).")
        elif margin.value < 30:
            summary.concerns.append(f"Low gross margin ({margin.value:.0f}%).")

    conc = _latest(metrics, MetricName.revenue_concentration)
    if conc and conc.value is not None and conc.value >= 25:
        summary.concerns.append(
            f"Revenue concentration risk — top customer ~{conc.value:.0f}% of revenue."
        )

    ebitda = _latest(metrics, MetricName.ebitda)
    if ebitda and ebitda.value is not None and ebitda.value < 0:
        summary.concerns.append("Negative EBITDA — not yet operating-profitable.")

    growth = _latest(metrics, MetricName.revenue_growth)
    if growth and growth.value is not None and growth.value >= 50:
        summary.highlights.append(
            f"Rapid revenue growth ({growth.value:+.0f}%)."
        )
    elif growth and growth.value is not None and growth.value < 0:
        summary.concerns.append(f"Declining revenue ({growth.value:+.0f}%).")

    # De-duplicate while preserving order.
    summary.highlights[:] = list(dict.fromkeys(summary.highlights))
    summary.concerns[:] = list(dict.fromkeys(summary.concerns))
