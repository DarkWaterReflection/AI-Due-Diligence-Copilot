"""Defensive parsing helpers for financial text and tables.

Pure functions with no external dependencies. Everything here tolerates messy,
real-world input (mixed currencies, ``k``/``m``/``bn`` suffixes, parenthesised
negatives, percent forms, ragged tables) and returns ``None`` rather than
raising. Kept dependency-free so it is trivially unit-testable.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from ...models.financial import MetricName, MetricUnit

# --- Currency & scale ------------------------------------------------------

CURRENCY_SYMBOLS = {"$": "USD", "€": "EUR", "£": "GBP", "¥": "JPY"}
CURRENCY_WORDS = {
    "usd": "USD",
    "us$": "USD",
    "dollar": "USD",
    "dollars": "USD",
    "eur": "EUR",
    "euro": "EUR",
    "euros": "EUR",
    "gbp": "GBP",
    "pound": "GBP",
    "pounds": "GBP",
    "£": "GBP",
}

_SCALE = {
    "k": 1e3,
    "thousand": 1e3,
    "thousands": 1e3,
    "m": 1e6,
    "mm": 1e6,
    "mn": 1e6,
    "million": 1e6,
    "millions": 1e6,
    "bn": 1e9,
    "b": 1e9,
    "billion": 1e9,
    "billions": 1e9,
}

# Number with optional currency symbol, thousands separators, decimal and a
# scale suffix. Parenthesised or leading-minus negatives are handled separately.
_MONEY_RE = re.compile(
    r"(?P<sym>[$€£¥])?\s*"
    r"(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"\s*(?P<scale>k|thousand[s]?|mm|mn|m|million[s]?|bn|b|billion[s]?)?",
    re.IGNORECASE,
)

_PERCENT_RE = re.compile(
    r"(?P<neg>[-(]?)\s*(?P<num>\d+(?:\.\d+)?)\s*(?:%|percent|pct)", re.IGNORECASE
)


@dataclass
class ParsedValue:
    """A number recovered from free text or a table cell."""

    value: float
    unit: MetricUnit
    currency: str = "USD"
    display: str = ""
    is_percent: bool = False


def _clean_number(raw: str) -> Optional[float]:
    """Turn a numeric token into a float, honouring parentheses negatives."""
    if raw is None:
        return None
    text = raw.strip()
    if not text:
        return None
    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1]
    if text.startswith("-"):
        negative = True
        text = text[1:]
    text = text.replace(",", "").replace("$", "").replace("€", "")
    text = text.replace("£", "").replace("¥", "").strip()
    if not re.fullmatch(r"\d+(?:\.\d+)?", text):
        return None
    try:
        val = float(text)
    except ValueError:
        return None
    return -val if negative else val


def parse_percent(text: str) -> Optional[ParsedValue]:
    """Parse the first percentage in ``text`` (e.g. '72%', '3.5 percent')."""
    if not text:
        return None
    m = _PERCENT_RE.search(text)
    if not m:
        return None
    val = _clean_number(m.group("num"))
    if val is None:
        return None
    if m.group("neg") in {"-", "("}:
        val = -val
    return ParsedValue(
        value=val,
        unit=MetricUnit.percent,
        display=m.group(0).strip(),
        is_percent=True,
    )


def parse_money(text: str) -> Optional[ParsedValue]:
    """Parse the first monetary/quantity value in ``text``.

    Normalises to base currency units (so ``$2.4M`` -> ``2_400_000`` with unit
    ``usd``). Returns ``None`` when no number is present.
    """
    if not text:
        return None
    # Guard: a lone percent should not be read as money.
    percent = parse_percent(text)
    stripped = text.strip()
    if percent is not None and _PERCENT_RE.fullmatch(stripped):
        return None

    negative = "(" in text and ")" in text
    m = _MONEY_RE.search(text)
    if not m:
        return None
    base = _clean_number(m.group("num"))
    if base is None:
        return None
    scale_tok = (m.group("scale") or "").lower()
    factor = _SCALE.get(scale_tok, 1.0)
    value = base * factor
    if negative and value > 0:
        value = -value

    currency = "USD"
    sym = m.group("sym")
    if sym and sym in CURRENCY_SYMBOLS:
        currency = CURRENCY_SYMBOLS[sym]
    else:
        low = text.lower()
        for word, code in CURRENCY_WORDS.items():
            if word in low:
                currency = code
                break

    if factor >= 1e9:
        unit = MetricUnit.usd
    else:
        unit = MetricUnit.usd
    return ParsedValue(
        value=value,
        unit=unit,
        currency=currency,
        display=m.group(0).strip(),
        is_percent=False,
    )


def parse_count(text: str) -> Optional[ParsedValue]:
    """Parse a plain integer count (e.g. headcount '45', '1,250 employees')."""
    if not text:
        return None
    m = re.search(r"(\d{1,3}(?:,\d{3})+|\d+)", text)
    if not m:
        return None
    val = _clean_number(m.group(1))
    if val is None:
        return None
    return ParsedValue(value=val, unit=MetricUnit.count, display=m.group(1))


# --- Period detection ------------------------------------------------------

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}

_PERIOD_PATTERNS = [
    (re.compile(r"\bFY\s?'?(\d{2,4})\b", re.IGNORECASE), "fy"),
    (re.compile(r"\bQ([1-4])\s?'?(\d{2,4})\b", re.IGNORECASE), "q_year"),
    (re.compile(r"\b([1-4])Q\s?'?(\d{2,4})\b", re.IGNORECASE), "q_year2"),
    (re.compile(r"\bQ([1-4])\b", re.IGNORECASE), "q_only"),
    (re.compile(r"\bH([12])\s?'?(\d{2,4})\b", re.IGNORECASE), "half"),
    (re.compile(r"\b(TTM|LTM)\b", re.IGNORECASE), "ttm"),
    (
        re.compile(
            r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*"
            r"\s?'?(\d{2,4})\b",
            re.IGNORECASE,
        ),
        "month",
    ),
    (re.compile(r"\b(20\d{2}|19\d{2})\b"), "year"),
]


def _norm_year(raw: str) -> int:
    y = int(raw)
    if y < 100:
        y += 2000 if y < 70 else 1900
    return y


def detect_period(text: str) -> Optional[str]:
    """Extract and normalise a fiscal-period label from ``text``.

    Returns labels such as ``'FY2023'``, ``'Q1 2024'``, ``'H1 2023'``,
    ``'Jan 2024'``, ``'2023'`` or ``'TTM'``. ``None`` when nothing is found.
    """
    if not text:
        return None
    for regex, kind in _PERIOD_PATTERNS:
        m = regex.search(text)
        if not m:
            continue
        if kind == "fy":
            return f"FY{_norm_year(m.group(1))}"
        if kind in {"q_year", "q_year2"}:
            q, y = (m.group(1), m.group(2)) if kind == "q_year" else (m.group(1), m.group(2))
            return f"Q{q} {_norm_year(y)}"
        if kind == "q_only":
            return f"Q{m.group(1)}"
        if kind == "half":
            return f"H{m.group(1)} {_norm_year(m.group(2))}"
        if kind == "ttm":
            return m.group(1).upper()
        if kind == "month":
            mon = m.group(1)[:3].lower()
            label = mon.capitalize()
            return f"{label} {_norm_year(m.group(2))}"
        if kind == "year":
            return str(int(m.group(1)))
    return None


def period_sort_key(period: Optional[str]) -> tuple:
    """Chronological sort key for a period label. Unknowns sort last."""
    if not period:
        return (9999, 9)
    p = period.strip()
    ttm = re.match(r"(TTM|LTM)", p, re.IGNORECASE)
    if ttm:
        return (9998, 0)
    fy = re.match(r"FY(\d{4})", p, re.IGNORECASE)
    if fy:
        return (int(fy.group(1)), 5)
    q = re.match(r"Q([1-4])\s+(\d{4})", p, re.IGNORECASE)
    if q:
        return (int(q.group(2)), int(q.group(1)))
    half = re.match(r"H([12])\s+(\d{4})", p, re.IGNORECASE)
    if half:
        return (int(half.group(2)), 2 + int(half.group(1)))
    mon = re.match(
        r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\s+(\d{4})",
        p,
        re.IGNORECASE,
    )
    if mon:
        return (int(mon.group(2)), _MONTHS.get(mon.group(1)[:3].lower(), 0) / 12)
    yr = re.match(r"(\d{4})$", p)
    if yr:
        return (int(yr.group(1)), 5)
    return (9999, 9)


def years_between(p1: Optional[str], p2: Optional[str]) -> Optional[float]:
    """Approximate fractional years between two period labels."""
    k1, k2 = period_sort_key(p1), period_sort_key(p2)
    if k1[0] >= 9998 or k2[0] >= 9998:
        return None
    return (k2[0] + k2[1] / 12.0) - (k1[0] + k1[1] / 12.0)


# --- Metric label matching -------------------------------------------------

# Ordered most-specific first. Each entry: (MetricName, pattern, unit hint).
# ``unit`` is a hint used when the cell/text itself is ambiguous.
_LABEL_PATTERNS: list[tuple[MetricName, re.Pattern, MetricUnit]] = [
    (MetricName.arr, re.compile(r"\b(arr|annual\s+recurring\s+revenue)\b", re.I), MetricUnit.usd),
    (MetricName.mrr, re.compile(r"\b(mrr|monthly\s+recurring\s+revenue)\b", re.I), MetricUnit.usd),
    (MetricName.gross_margin, re.compile(r"gross\s+margin", re.I), MetricUnit.percent),
    (MetricName.gross_profit, re.compile(r"gross\s+profit", re.I), MetricUnit.usd),
    (MetricName.ebitda, re.compile(r"\bebitda\b", re.I), MetricUnit.usd),
    (MetricName.net_income, re.compile(r"net\s+(income|loss|profit|earnings)", re.I), MetricUnit.usd),
    (MetricName.operating_expenses, re.compile(r"(operating\s+expenses|opex|total\s+expenses)", re.I), MetricUnit.usd),
    (MetricName.burn_rate, re.compile(r"(burn\s*rate|monthly\s+burn|net\s+burn|cash\s+burn)", re.I), MetricUnit.usd),
    (MetricName.cash_runway, re.compile(r"\brunway\b", re.I), MetricUnit.months),
    (MetricName.cash_balance, re.compile(r"(cash\s+balance|cash\s+(and|&)\s+(cash\s+)?equivalents|cash\s+on\s+hand|cash\s+position|ending\s+cash)", re.I), MetricUnit.usd),
    (MetricName.cac, re.compile(r"\b(cac|customer\s+acquisition\s+cost)\b", re.I), MetricUnit.usd),
    (MetricName.ltv_cac_ratio, re.compile(r"(ltv\s*[:/]\s*cac|ltv\s*to\s*cac)", re.I), MetricUnit.ratio),
    (MetricName.ltv, re.compile(r"\b(ltv|cltv|lifetime\s+value)\b", re.I), MetricUnit.usd),
    (MetricName.customer_churn, re.compile(r"churn", re.I), MetricUnit.percent),
    (MetricName.revenue_concentration, re.compile(r"(revenue\s+concentration|customer\s+concentration|top\s+customer)", re.I), MetricUnit.percent),
    (MetricName.headcount_growth, re.compile(r"(headcount\s+growth|employee\s+growth)", re.I), MetricUnit.percent),
    (MetricName.headcount, re.compile(r"(headcount|employees|\bftes?\b|full[-\s]?time|team\s+size|staff)", re.I), MetricUnit.count),
    (MetricName.capital_raised, re.compile(r"(capital\s+raised|amount\s+raised|total\s+raised|funds?\s+raised|proceeds)", re.I), MetricUnit.usd),
    (MetricName.valuation, re.compile(r"(valuation|post[-\s]?money|pre[-\s]?money|enterprise\s+value)", re.I), MetricUnit.usd),
    (MetricName.funding_round, re.compile(r"(series\s+[a-e]\b|seed\s+round|pre[-\s]?seed|funding\s+round)", re.I), MetricUnit.usd),
    (MetricName.revenue_growth, re.compile(r"(revenue\s+growth|yoy\s+growth|growth\s+rate|sales\s+growth)", re.I), MetricUnit.percent),
    (MetricName.revenue, re.compile(r"(revenue|net\s+sales|total\s+sales|topline|top\s+line|turnover)", re.I), MetricUnit.usd),
]


def match_metric(label: str) -> Optional[tuple[MetricName, MetricUnit]]:
    """Return the metric a row/label refers to, most-specific match first."""
    if not label:
        return None
    for name, pattern, unit in _LABEL_PATTERNS:
        if pattern.search(label):
            return name, unit
    return None


# Metrics that are naturally expressed as a percentage.
PERCENT_METRICS = {
    MetricName.gross_margin,
    MetricName.customer_churn,
    MetricName.revenue_growth,
    MetricName.headcount_growth,
    MetricName.revenue_concentration,
}

# Metrics naturally expressed as a count.
COUNT_METRICS = {MetricName.headcount}

# Metrics naturally expressed as a ratio.
RATIO_METRICS = {MetricName.ltv_cac_ratio}
