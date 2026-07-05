"""Two-stage financial metric extractor.

Stage 1 is a deterministic pass over parsed tables and text: label-matching,
currency/percent parsing and period detection recover metrics with high
confidence and exact citations. Stage 2 asks the injected LLM to fill *only*
the metrics stage 1 could not find, with a strict-JSON prompt and tolerant
parsing so malformed output never crashes the pipeline.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from typing import Optional, Sequence

from ...models.chunk import Citation
from ...models.document import ParsedDocument, ParsedTable
from ...models.financial import (
    ExtractionMethod,
    FinancialMetric,
    FinancialSummary,
    MetricName,
    MetricUnit,
)
from ..interfaces import FinancialAnalyzer, LLMService
from .computations import compute_derived, populate_flags
from .parsing import (
    COUNT_METRICS,
    PERCENT_METRICS,
    RATIO_METRICS,
    ParsedValue,
    detect_period,
    match_metric,
    parse_count,
    parse_money,
    parse_percent,
    period_sort_key,
)
from .trends import analyze_trends

# Metrics stage 2 (LLM) may try to recover; derived metrics are excluded since
# they come from ``computations``.
_LLM_TARGET_METRICS = [
    MetricName.revenue,
    MetricName.arr,
    MetricName.mrr,
    MetricName.gross_margin,
    MetricName.ebitda,
    MetricName.burn_rate,
    MetricName.cash_balance,
    MetricName.cac,
    MetricName.ltv,
    MetricName.customer_churn,
    MetricName.headcount,
    MetricName.capital_raised,
    MetricName.valuation,
    MetricName.net_income,
    MetricName.gross_profit,
    MetricName.operating_expenses,
]

_MAX_DOC_CHARS = 6000  # per-document text budget fed to the LLM
_MAX_TABLES_PER_DOC = 12


def _parse_value_for(metric: MetricName, text: str) -> Optional[ParsedValue]:
    """Parse a cell/phrase using the parser appropriate to the metric."""
    if metric in PERCENT_METRICS:
        return parse_percent(text)
    if metric in COUNT_METRICS:
        # Prefer a count, but fall back to money-style parse for '1.2k' forms.
        return parse_count(text) or parse_money(text)
    if metric in RATIO_METRICS:
        pv = parse_money(text)
        if pv is not None:
            pv.unit = MetricUnit.ratio
        return pv
    return parse_money(text)


def _citation(doc: ParsedDocument, page: Optional[int], snippet: str, section: Optional[str]) -> Citation:
    return Citation(
        document_id=doc.metadata.document_id,
        document_name=doc.metadata.filename,
        page=page,
        section=section,
        snippet=(snippet or "")[:400],
    )


class TwoStageFinancialAnalyzer(FinancialAnalyzer):
    """Deterministic-first, LLM-fallback implementation of ``FinancialAnalyzer``."""

    def __init__(self, llm: LLMService) -> None:
        self._llm = llm

    # -- Public interface ---------------------------------------------------

    async def extract_metrics(
        self, documents: Sequence[ParsedDocument]
    ) -> FinancialSummary:
        deterministic: list[FinancialMetric] = []
        for doc in documents:
            deterministic.extend(self._from_tables(doc))
            deterministic.extend(self._from_text(doc))
        deterministic = _dedupe(deterministic)

        found_names = {m.name for m in deterministic}
        missing = [n for n in _LLM_TARGET_METRICS if n not in found_names]
        inferred: list[FinancialMetric] = []
        if missing and documents:
            inferred = await self._llm_fill(documents, missing)
        stage_one = _dedupe(deterministic + inferred)

        derived = compute_derived(list(documents), stage_one)
        all_metrics = _dedupe(stage_one + derived)

        summary = FinancialSummary(metrics=all_metrics)
        summary.currency = _dominant_currency(all_metrics)
        summary.as_of_period = _latest_period(all_metrics)
        analyze_trends(summary)
        populate_flags(summary)
        return summary

    def analyze_trends(self, summary: FinancialSummary) -> FinancialSummary:
        return analyze_trends(summary)

    # -- Stage 1a: tables ---------------------------------------------------

    def _from_tables(self, doc: ParsedDocument) -> list[FinancialMetric]:
        out: list[FinancialMetric] = []
        for table in (doc.tables or [])[:_MAX_TABLES_PER_DOC]:
            try:
                out.extend(self._table_metrics(doc, table))
            except Exception:  # never let one messy table break the run
                continue
        return out

    def _table_metrics(self, doc: ParsedDocument, table: ParsedTable) -> list[FinancialMetric]:
        headers = [str(h) for h in (table.headers or [])]
        rows = [[str(c) for c in row] for row in (table.rows or [])]
        if not rows:
            return []

        # Detect orientation: if most first-column cells are periods, the table
        # is transposed (periods down the side, metrics across the top).
        first_col = [r[0] for r in rows if r]
        period_hits = sum(1 for c in first_col if detect_period(c))
        transposed = first_col and period_hits >= max(2, len(first_col) // 2)

        if transposed:
            return self._table_metrics_transposed(doc, table, headers, rows)
        return self._table_metrics_standard(doc, table, headers, rows)

    def _table_metrics_standard(
        self, doc: ParsedDocument, table: ParsedTable, headers: list[str], rows: list[list[str]]
    ) -> list[FinancialMetric]:
        """Row label in column 0; period from the aligned header cell."""
        out: list[FinancialMetric] = []
        # A single fallback period for the whole table (caption/header text).
        table_period = detect_period(" ".join(headers)) or detect_period(table.caption or "")
        for row in rows:
            if not row:
                continue
            label = row[0]
            match = match_metric(label)
            if not match:
                continue
            name, _hint = match
            for j in range(1, len(row)):
                cell = row[j]
                pv = _parse_value_for(name, cell)
                if pv is None:
                    continue
                header = headers[j] if j < len(headers) else ""
                period = detect_period(header) or table_period
                out.append(
                    self._make_metric(
                        doc, table, name, pv, period,
                        snippet=f"{label}: {cell}",
                    )
                )
        return out

    def _table_metrics_transposed(
        self, doc: ParsedDocument, table: ParsedTable, headers: list[str], rows: list[list[str]]
    ) -> list[FinancialMetric]:
        """Period down column 0; metric label in each header cell."""
        out: list[FinancialMetric] = []
        col_metric: dict[int, tuple[MetricName, MetricUnit]] = {}
        for j, header in enumerate(headers):
            m = match_metric(header)
            if m:
                col_metric[j] = m
        if not col_metric:
            return out
        for row in rows:
            if not row:
                continue
            period = detect_period(row[0])
            for j, (name, _hint) in col_metric.items():
                if j >= len(row):
                    continue
                pv = _parse_value_for(name, row[j])
                if pv is None:
                    continue
                out.append(
                    self._make_metric(
                        doc, table, name, pv, period,
                        snippet=f"{headers[j] if j < len(headers) else name.value} ({row[0]}): {row[j]}",
                    )
                )
        return out

    def _make_metric(
        self,
        doc: ParsedDocument,
        table: ParsedTable,
        name: MetricName,
        pv: ParsedValue,
        period: Optional[str],
        snippet: str,
    ) -> FinancialMetric:
        return FinancialMetric(
            name=name,
            value=pv.value,
            display_value=pv.display,
            unit=pv.unit,
            period=period,
            currency=pv.currency,
            source=_citation(doc, table.page, snippet, table.caption),
            extraction_method=ExtractionMethod.extracted,
            confidence=0.9,
        )

    # -- Stage 1b: free text ------------------------------------------------

    def _from_text(self, doc: ParsedDocument) -> list[FinancialMetric]:
        text = doc.full_text or ""
        if not text:
            # Fall back to text elements when no concatenated text is present.
            text = "\n".join(
                e.text for e in doc.elements if getattr(e, "text", None)
            )
        if not text:
            return []
        out: list[FinancialMetric] = []
        segments = re.split(r"(?<=[.!?])\s+|\n+", text)
        for seg in segments:
            seg = seg.strip()
            if not seg or len(seg) > 400:
                continue
            match = match_metric(seg)
            if not match:
                continue
            name, _hint = match
            pv = _parse_value_for(name, seg)
            if pv is None or pv.value is None:
                continue
            period = detect_period(seg)
            out.append(
                FinancialMetric(
                    name=name,
                    value=pv.value,
                    display_value=pv.display,
                    unit=pv.unit,
                    period=period,
                    currency=pv.currency,
                    source=_citation(doc, None, seg, None),
                    extraction_method=ExtractionMethod.extracted,
                    confidence=0.7,
                )
            )
        return out

    # -- Stage 2: LLM fill --------------------------------------------------

    async def _llm_fill(
        self, documents: Sequence[ParsedDocument], missing: list[MetricName]
    ) -> list[FinancialMetric]:
        context = _build_llm_context(documents)
        if not context.strip():
            return []
        prompt = _build_llm_prompt(missing, context)
        try:
            text, _usage = await self._llm.complete(
                prompt=prompt,
                system=(
                    "You are a financial analyst extracting metrics from data-room "
                    "documents. Return ONLY valid JSON. Never invent numbers; omit "
                    "any metric you cannot ground in the provided text."
                ),
                max_tokens=1500,
                temperature=0.0,
            )
        except Exception:
            return []
        records = _loads_json_array(text)
        return self._records_to_metrics(records, missing, documents)

    def _records_to_metrics(
        self,
        records: list[dict],
        missing: list[MetricName],
        documents: Sequence[ParsedDocument],
    ) -> list[FinancialMetric]:
        allowed = {m.value for m in missing}
        default_doc = documents[0] if documents else None
        out: list[FinancialMetric] = []
        for rec in records:
            if not isinstance(rec, dict):
                continue
            raw_name = str(rec.get("name", "")).strip().lower()
            if raw_name not in allowed:
                continue
            try:
                name = MetricName(raw_name)
            except ValueError:
                continue
            value = _coerce_float(rec.get("value"))
            display = rec.get("display_value") or rec.get("display")
            if value is None and not display:
                continue
            unit = _coerce_unit(rec.get("unit"), name)
            snippet = str(rec.get("snippet") or rec.get("evidence") or display or "")
            doc = _match_doc(documents, snippet) or default_doc
            cite = (
                _citation(doc, None, snippet, None) if doc is not None else None
            )
            confidence = _coerce_float(rec.get("confidence"))
            out.append(
                FinancialMetric(
                    name=name,
                    value=value,
                    display_value=str(display) if display else None,
                    unit=unit,
                    period=(str(rec["period"]) if rec.get("period") else None),
                    currency=str(rec.get("currency") or "USD")[:3].upper() or "USD",
                    source=cite,
                    extraction_method=ExtractionMethod.inferred,
                    confidence=confidence if confidence is not None else 0.5,
                    notes="Recovered by LLM fallback; verify against source.",
                )
            )
        return out


# --- Module helpers --------------------------------------------------------


def _dedupe(metrics: list[FinancialMetric]) -> list[FinancialMetric]:
    """Drop exact (name, period, rounded-value) duplicates, keep best confidence."""
    best: dict[tuple, FinancialMetric] = {}
    for m in metrics:
        key = (
            m.name,
            m.period,
            round(m.value, 4) if m.value is not None else None,
            m.extraction_method,
        )
        cur = best.get(key)
        if cur is None or m.confidence > cur.confidence:
            best[key] = m
    return list(best.values())


def _dominant_currency(metrics: list[FinancialMetric]) -> str:
    counts = Counter(m.currency for m in metrics if m.currency)
    return counts.most_common(1)[0][0] if counts else "USD"


def _latest_period(metrics: list[FinancialMetric]) -> Optional[str]:
    periods = [m.period for m in metrics if m.period]
    if not periods:
        return None
    return sorted(periods, key=period_sort_key)[-1]


def _build_llm_context(documents: Sequence[ParsedDocument]) -> str:
    parts: list[str] = []
    for doc in documents:
        chunk = [f"### DOCUMENT: {doc.metadata.filename}"]
        for table in (doc.tables or [])[:_MAX_TABLES_PER_DOC]:
            if table.markdown:
                chunk.append(table.markdown)
            elif table.headers or table.rows:
                chunk.append(" | ".join(table.headers))
                for row in table.rows[:30]:
                    chunk.append(" | ".join(str(c) for c in row))
        text = doc.full_text or ""
        if text:
            chunk.append(text[:_MAX_DOC_CHARS])
        parts.append("\n".join(chunk))
    return "\n\n".join(parts)[: _MAX_DOC_CHARS * max(1, len(documents))]


def _build_llm_prompt(missing: list[MetricName], context: str) -> str:
    names = ", ".join(m.value for m in missing)
    return (
        f"From the data-room content below, extract ONLY these financial metrics "
        f"if they are explicitly present: {names}.\n\n"
        "Return a JSON array. Each element:\n"
        '{"name": <one of the metric ids above>, "value": <number or null>, '
        '"display_value": <original text e.g. "$1.2M">, '
        '"unit": <"usd"|"percent"|"ratio"|"months"|"count">, '
        '"period": <e.g. "FY2023" or null>, "currency": <"USD">, '
        '"confidence": <0..1>, "snippet": <verbatim supporting text>}\n\n'
        "Rules: omit metrics not present; never guess; snippet must be copied "
        "verbatim from the content. Output JSON only, no prose.\n\n"
        f"CONTENT:\n{context}"
    )


def _loads_json_array(text: str) -> list[dict]:
    """Best-effort parse of a JSON array from possibly-noisy LLM output."""
    if not text:
        return []
    # Strip code fences.
    cleaned = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    candidates = [cleaned]
    start, end = cleaned.find("["), cleaned.rfind("]")
    if start != -1 and end != -1 and end > start:
        candidates.append(cleaned[start : end + 1])
    for cand in candidates:
        try:
            data = json.loads(cand)
        except (json.JSONDecodeError, ValueError):
            continue
        if isinstance(data, list):
            return [d for d in data if isinstance(d, dict)]
        if isinstance(data, dict):
            for key in ("metrics", "data", "results"):
                if isinstance(data.get(key), list):
                    return [d for d in data[key] if isinstance(d, dict)]
            return [data]
    return []


def _coerce_float(value) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    m = re.search(r"-?\d+(?:\.\d+)?", str(value).replace(",", ""))
    return float(m.group(0)) if m else None


def _coerce_unit(raw, name: MetricName) -> MetricUnit:
    if raw:
        try:
            return MetricUnit(str(raw).strip().lower())
        except ValueError:
            pass
    if name in PERCENT_METRICS:
        return MetricUnit.percent
    if name in COUNT_METRICS:
        return MetricUnit.count
    if name in RATIO_METRICS:
        return MetricUnit.ratio
    return MetricUnit.usd


def _match_doc(documents: Sequence[ParsedDocument], snippet: str) -> Optional[ParsedDocument]:
    """Attribute an LLM snippet back to the document it came from."""
    if not snippet:
        return None
    probe = snippet[:60].lower()
    for doc in documents:
        hay = (doc.full_text or "").lower()
        if probe and probe in hay:
            return doc
    return None
