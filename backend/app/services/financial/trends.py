"""Trend-series construction and cross-metric consistency checks.

Builds a ``FinancialTrend`` per metric across periods, annotates direction,
CAGR and inflection commentary, and flags divergences (e.g. revenue growth
that badly lags headcount growth). Operates in place on a ``FinancialSummary``.
"""

from __future__ import annotations

from typing import Optional

from ...models.financial import (
    FinancialMetric,
    FinancialSummary,
    FinancialTrend,
    MetricName,
    MetricUnit,
)
from .parsing import period_sort_key, years_between

# Metrics worth plotting as a time series.
_TREND_METRICS = [
    MetricName.revenue,
    MetricName.arr,
    MetricName.mrr,
    MetricName.gross_margin,
    MetricName.ebitda,
    MetricName.net_income,
    MetricName.burn_rate,
    MetricName.cash_balance,
    MetricName.headcount,
    MetricName.customer_churn,
    MetricName.revenue_growth,
]


def _points_for(metrics: list[FinancialMetric], name: MetricName) -> list[FinancialMetric]:
    pts = [m for m in metrics if m.name == name and m.value is not None and m.period]
    pts.sort(key=lambda m: period_sort_key(m.period))
    # Collapse duplicate periods, keeping the highest-confidence observation.
    seen: dict[str, FinancialMetric] = {}
    for m in pts:
        cur = seen.get(m.period or "")
        if cur is None or m.confidence > cur.confidence:
            seen[m.period or ""] = m
    return sorted(seen.values(), key=lambda m: period_sort_key(m.period))


def _cagr(points: list[FinancialMetric]) -> Optional[float]:
    if len(points) < 2:
        return None
    first, last = points[0], points[-1]
    if not first.value or first.value <= 0 or last.value is None or last.value <= 0:
        return None
    yrs = years_between(first.period, last.period)
    if not yrs or yrs <= 0:
        return None
    try:
        return (last.value / first.value) ** (1.0 / yrs) - 1.0
    except (ValueError, ZeroDivisionError):
        return None


def _direction(points: list[FinancialMetric]) -> str:
    vals = [p.value for p in points if p.value is not None]
    if len(vals) < 2:
        return "flat"
    deltas = [b - a for a, b in zip(vals, vals[1:])]
    ups = sum(1 for d in deltas if d > 0)
    downs = sum(1 for d in deltas if d < 0)
    spread = max(vals) - min(vals)
    base = abs(vals[0]) or 1.0
    if spread / base < 0.02:
        return "flat"
    if ups and downs:
        # Mixed signs -> volatile unless one direction clearly dominates.
        if abs(ups - downs) <= 1:
            return "volatile"
    net = vals[-1] - vals[0]
    return "improving" if net > 0 else "declining"


def _commentary(name: MetricName, points: list[FinancialMetric], cagr: Optional[float]) -> str:
    first, last = points[0], points[-1]
    span = f"{first.period} to {last.period}"
    piece = f"{name.value.replace('_', ' ')} moved from {first.display_value or first.value} " \
            f"to {last.display_value or last.value} ({span})."
    if cagr is not None:
        piece += f" CAGR ~{cagr * 100:+.0f}%."
    # Inflection: sign change in successive deltas.
    vals = [p.value for p in points if p.value is not None]
    for i in range(1, len(vals) - 1):
        d1, d2 = vals[i] - vals[i - 1], vals[i + 1] - vals[i]
        if d1 * d2 < 0:
            piece += f" Inflection around {points[i + 1].period}."
            break
    return piece


def build_trends(summary: FinancialSummary) -> list[FinancialTrend]:
    """Construct trend series for every plottable metric with >=2 points."""
    trends: list[FinancialTrend] = []
    for name in _TREND_METRICS:
        points = _points_for(summary.metrics, name)
        if len(points) < 2:
            continue
        cagr = _cagr(points)
        trend = FinancialTrend(
            name=name,
            unit=points[-1].unit if points else MetricUnit.unknown,
            points=points,
            cagr=round(cagr, 4) if cagr is not None else None,
            direction=_direction(points),
            commentary=_commentary(name, points, cagr),
        )
        trends.append(trend)
    return trends


def _consistency_checks(summary: FinancialSummary) -> None:
    """Flag divergences between related trends into ``summary.concerns``."""
    by_name = {t.name: t for t in summary.trends}
    rev = by_name.get(MetricName.revenue)
    head = by_name.get(MetricName.headcount)
    if rev and head and rev.cagr is not None and head.cagr is not None:
        # Headcount outpacing revenue by >20 points of CAGR is a burn concern.
        if head.cagr - rev.cagr > 0.20:
            summary.concerns.append(
                f"Headcount is growing faster than revenue "
                f"(headcount CAGR {head.cagr * 100:+.0f}% vs revenue {rev.cagr * 100:+.0f}%) "
                "— efficiency/leverage concern."
            )

    burn = by_name.get(MetricName.burn_rate)
    if burn and burn.direction == "improving":
        # 'improving' burn value means burn is rising (larger number).
        summary.concerns.append("Burn rate is trending upward across the series.")

    margin = by_name.get(MetricName.gross_margin)
    if margin and margin.direction == "declining":
        summary.concerns.append("Gross margin is compressing over time.")

    churn = by_name.get(MetricName.customer_churn)
    if churn and churn.direction == "improving":
        summary.concerns.append("Customer churn is rising across periods.")


def analyze_trends(summary: FinancialSummary) -> FinancialSummary:
    """Populate ``summary.trends`` and run cross-metric consistency checks.

    Mutates and returns the same summary object (per the interface contract).
    """
    summary.trends = build_trends(summary)
    _consistency_checks(summary)
    summary.concerns[:] = list(dict.fromkeys(summary.concerns))
    return summary
