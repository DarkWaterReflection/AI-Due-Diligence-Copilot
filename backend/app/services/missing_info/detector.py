"""Missing-information detector.

``ChecklistMissingInfoDetector`` implements the :class:`MissingInfoDetector`
contract. It diffs the expected-artifact checklist against what was actually
ingested and extracted, emits prioritized :class:`MissingInfoItem` gaps, and
generates :class:`DiligenceQuestion` follow-ups.

Question generation is deterministic-first: every checklist entry ships a
tested template question so the report is never empty even without an LLM. An
optional LLM refinement pass rewrites those templates into sharper, context-
aware questions; if the LLM is unavailable or returns unparseable output the
deterministic templates stand. The detector depends only on the LLM service and
the shared model layer (no ``app.core`` import).
"""

from __future__ import annotations

import json
import re
from typing import Optional, Sequence

from ...models.document import DocumentType, ParsedDocument
from ...models.financial import FinancialSummary, MetricName
from ...models.missing_info import (
    DiligenceQuestion,
    MissingInfoItem,
    MissingInfoReport,
    Priority,
)
from ..interfaces import LLMService, MissingInfoDetector
from .checklist import (
    DOCUMENT_CHECKLIST,
    METRIC_CHECKLIST,
    DocumentExpectation,
    MetricExpectation,
)

_SYSTEM_PROMPT = (
    "You are an investment due-diligence analyst refining diligence request "
    "questions. Given a list of information gaps, produce one crisp, "
    "professional question per gap that could be sent to company management. "
    "Reply with a single valid JSON object and nothing else."
)

_PRIORITY_RANK = {Priority.p0: 0, Priority.p1: 1, Priority.p2: 2, Priority.p3: 3}


class ChecklistMissingInfoDetector(MissingInfoDetector):
    """Checklist-diff gap detector with LLM question refinement."""

    def __init__(self, llm: LLMService, refine_questions: bool = True) -> None:
        self._llm = llm
        self._refine = refine_questions

    async def detect(
        self,
        documents: Sequence[ParsedDocument],
        financials: Optional[FinancialSummary] = None,
    ) -> MissingInfoReport:
        present_types = _present_document_types(documents)
        present_metrics = _present_metrics(financials)

        items: list[MissingInfoItem] = []
        # Map item id -> template question so refinement can be threaded back.
        templates: dict[str, str] = {}

        # 1) Document ecology gaps.
        doc_satisfied = 0
        for exp in DOCUMENT_CHECKLIST:
            if exp.satisfied_by & present_types:
                doc_satisfied += 1
                continue
            item = _item_from_document(exp)
            items.append(item)
            templates[item.id] = exp.question

        # 2) KPI / metric gaps.
        metric_satisfied = 0
        for mexp in METRIC_CHECKLIST:
            satisfied = mexp.metric in present_metrics or bool(
                mexp.alternatives & present_metrics
            )
            if satisfied:
                metric_satisfied += 1
                continue
            item = _item_from_metric(mexp)
            items.append(item)
            templates[item.id] = mexp.question

        total_expected = len(DOCUMENT_CHECKLIST) + len(METRIC_CHECKLIST)
        satisfied = doc_satisfied + metric_satisfied
        coverage = satisfied / total_expected if total_expected else None

        items.sort(key=lambda it: _PRIORITY_RANK.get(it.priority, 9))

        questions = await self._build_questions(items, templates)

        return MissingInfoReport(
            items=items,
            questions=questions,
            coverage_score=round(coverage, 3) if coverage is not None else None,
        )

    # -- question generation -------------------------------------------------

    async def _build_questions(
        self, items: Sequence[MissingInfoItem], templates: dict[str, str]
    ) -> list[DiligenceQuestion]:
        # Deterministic baseline questions (always available).
        base: list[DiligenceQuestion] = []
        for item in items:
            text = templates.get(item.id) or _generic_question(item)
            base.append(
                DiligenceQuestion(
                    question=text,
                    category=item.category,
                    priority=item.priority,
                    rationale=item.rationale,
                    related_item_id=item.id,
                )
            )

        if not self._refine or not base:
            return base

        refined = await self._refine_questions(items, base)
        return refined or base

    async def _refine_questions(
        self, items: Sequence[MissingInfoItem], base: Sequence[DiligenceQuestion]
    ) -> Optional[list[DiligenceQuestion]]:
        prompt = _refine_prompt(items, base)
        try:
            text, _usage = await self._llm.complete(
                prompt=prompt,
                system=_SYSTEM_PROMPT,
                max_tokens=1200,
                temperature=0.2,
            )
        except Exception:
            return None

        parsed = _parse_json_object(text)
        if not parsed:
            return None
        mapping = parsed.get("questions")
        if not isinstance(mapping, list):
            return None

        by_id = {q.related_item_id: q for q in base}
        refined: list[DiligenceQuestion] = []
        used: set[str] = set()
        for entry in mapping:
            if not isinstance(entry, dict):
                continue
            item_id = _clean_str(entry.get("item_id"))
            new_text = _clean_str(entry.get("question"))
            if not item_id or item_id not in by_id or not new_text:
                continue
            src = by_id[item_id]
            refined.append(
                DiligenceQuestion(
                    question=new_text,
                    category=src.category,
                    priority=src.priority,
                    rationale=src.rationale,
                    related_item_id=item_id,
                )
            )
            used.add(item_id)

        # Keep deterministic questions for any items the LLM skipped.
        for q in base:
            if q.related_item_id not in used:
                refined.append(q)

        return refined or None


# --- Item construction ------------------------------------------------------


def _item_from_document(exp: DocumentExpectation) -> MissingInfoItem:
    return MissingInfoItem(
        category=exp.category,
        priority=exp.priority,
        title=f"Missing: {exp.title}",
        description=(
            f"No document of type(s) "
            f"{', '.join(sorted(t.value for t in exp.satisfied_by))} was found "
            "in the data room."
        ),
        rationale=exp.rationale,
        related_risk=exp.related_risk,
    )


def _item_from_metric(mexp: MetricExpectation) -> MissingInfoItem:
    from ...models.missing_info import MissingInfoCategory

    return MissingInfoItem(
        category=MissingInfoCategory.kpis,
        priority=mexp.priority,
        title=f"Missing KPI: {mexp.title}",
        description=(
            f"The metric '{mexp.metric.value}' was not extracted from any "
            "ingested financial material."
        ),
        rationale=mexp.rationale,
        related_risk=mexp.related_risk,
    )


# --- Data-room introspection ------------------------------------------------


def _present_document_types(
    documents: Sequence[ParsedDocument],
) -> set[DocumentType]:
    return {doc.metadata.document_type for doc in documents}


def _present_metrics(
    financials: Optional[FinancialSummary],
) -> set[MetricName]:
    if financials is None:
        return set()
    present: set[MetricName] = set()
    for m in financials.metrics:
        # Only count a metric as "present" if it actually carries a value.
        if m.value is not None or m.display_value:
            present.add(m.name)
    return present


# --- Prompt + parsing helpers -----------------------------------------------


def _refine_prompt(
    items: Sequence[MissingInfoItem], base: Sequence[DiligenceQuestion]
) -> str:
    lines = [
        "The following information gaps were detected in a company's data room.",
        "For each gap, write one concise, specific question to send to management.",
        "",
        "GAPS:",
    ]
    for q in base:
        lines.append(
            json.dumps(
                {
                    "item_id": q.related_item_id,
                    "priority": q.priority.value,
                    "gap": _item_title(items, q.related_item_id),
                    "why_it_matters": q.rationale or "",
                    "draft_question": q.question,
                }
            )
        )
    lines.append("")
    lines.append("Respond with ONLY this JSON shape:")
    lines.append(
        json.dumps(
            {
                "questions": [
                    {"item_id": "<echo the item_id>", "question": "<refined question>"}
                ]
            },
            indent=2,
        )
    )
    return "\n".join(lines)


def _item_title(items: Sequence[MissingInfoItem], item_id: Optional[str]) -> str:
    for it in items:
        if it.id == item_id:
            return it.title
    return ""


def _generic_question(item: MissingInfoItem) -> str:
    return f"Please provide information addressing the gap: {item.title}."


def _parse_json_object(text: str) -> Optional[dict]:
    """Best-effort extraction of a single JSON object from an LLM response."""
    if not text:
        return None
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```[a-zA-Z]*\n?", "", stripped)
        stripped = re.sub(r"\n?```$", "", stripped).strip()
    try:
        obj = json.loads(stripped)
        return obj if isinstance(obj, dict) else None
    except (json.JSONDecodeError, ValueError):
        pass
    start = stripped.find("{")
    if start == -1:
        return None
    depth = 0
    for i in range(start, len(stripped)):
        ch = stripped[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    obj = json.loads(stripped[start : i + 1])
                    return obj if isinstance(obj, dict) else None
                except (json.JSONDecodeError, ValueError):
                    return None
    return None


def _clean_str(value: object) -> Optional[str]:
    if isinstance(value, str):
        s = value.strip()
        return s or None
    return None


__all__ = ["ChecklistMissingInfoDetector"]
