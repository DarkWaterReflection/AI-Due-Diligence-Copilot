"""Analysis-section generation from retrieved context.

``generate_section`` builds a numbered evidence block from ``RetrievalResult``s,
calls the LLM client, parses the JSON robustly (never crashing on bad model
output), maps cited chunk ids back to ``Citation`` objects, and computes claim /
section confidence from the evidence-level mix.

The context-block builder and JSON parser here are shared by ``chat.py``.
"""

from __future__ import annotations

import json
import re
from typing import Any, Optional, Sequence

from ...models.analysis import AnalysisSection, Claim, EvidenceLevel
from ...models.api import UsageStats
from ...models.chunk import Citation, RetrievalResult
from . import confidence, prompts
from .client import KIND_SECTION, LLMClient

# Trim long chunks so prompts stay bounded.
_MAX_CHUNK_CHARS = 1200

_CITE_INLINE_RE = re.compile(r"\[C:([^\]\s]+)\]")


# --- Shared context / parsing helpers ---------------------------------------


def build_context_block(
    context: Sequence[RetrievalResult],
) -> tuple[str, dict[str, Citation]]:
    """Render retrieval results as a numbered, citation-keyed evidence block.

    Returns the text block plus a map ``chunk_id -> Citation`` for resolving the
    ids the model cites back into concrete source pointers.
    """
    lines: list[str] = []
    cite_map: dict[str, Citation] = {}
    for i, result in enumerate(context, start=1):
        chunk = result.chunk
        cite_map[chunk.id] = result.citation
        loc = _location(result.citation)
        text = (chunk.text or "").strip()
        if len(text) > _MAX_CHUNK_CHARS:
            text = text[:_MAX_CHUNK_CHARS].rstrip() + " …"
        header = f"{i}. [C:{chunk.id}] {chunk.document_name}{loc} ({chunk.document_type.value})"
        lines.append(f"{header}\n{text}")
    return "\n\n".join(lines), cite_map


def _location(citation: Citation) -> str:
    if citation.page is not None:
        return f" p.{citation.page}"
    if citation.slide is not None:
        return f" slide {citation.slide}"
    if citation.section:
        return f" — {citation.section}"
    return ""


def parse_json(text: str) -> Optional[dict[str, Any]]:
    """Best-effort recovery of a JSON object from model output.

    Handles fenced (```json … ```) and unfenced output and falls back to the
    outermost brace span. Returns ``None`` if nothing usable is found — callers
    must degrade gracefully rather than crash.
    """
    if not text:
        return None
    candidate = text.strip()

    # Strip a leading/trailing markdown fence if present.
    if candidate.startswith("```"):
        candidate = re.sub(r"^```[a-zA-Z0-9]*\s*", "", candidate)
        candidate = re.sub(r"\s*```$", "", candidate).strip()

    for attempt in (candidate, _outermost_object(candidate)):
        if not attempt:
            continue
        try:
            parsed = json.loads(attempt)
            if isinstance(parsed, dict):
                return parsed
        except (ValueError, TypeError):
            continue
    return None


def _outermost_object(text: str) -> Optional[str]:
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    return None


# --- Section generation ------------------------------------------------------


async def generate_section(
    client: LLMClient,
    section_name: str,
    context: Sequence[RetrievalResult],
    instructions: Optional[str] = None,
    *,
    max_tokens: int = 1800,
) -> tuple[AnalysisSection, UsageStats]:
    """Generate one evidence-labeled analysis section from retrieved context."""
    context_block, cite_map = build_context_block(context)
    prompt = prompts.build_section_prompt(section_name, context_block, instructions)
    text, usage = await client.generate(
        system=prompts.SYSTEM_PROMPT,
        prompt=prompt,
        max_tokens=max_tokens,
        temperature=0.2,
        kind=KIND_SECTION,
    )

    data = parse_json(text)
    if data is None:
        # Degrade to a raw-text section with zero verified claims — never crash.
        section = AnalysisSection(
            name=section_name,
            content=text.strip(),
            claims=[],
            citations=_citations_from_text(text, cite_map),
        )
        return section, usage

    content = str(data.get("content") or "").strip() or text.strip()
    claims = _build_claims(data.get("claims"), cite_map)
    section_citations = _collect_section_citations(claims, content, cite_map)
    section = AnalysisSection(
        name=section_name,
        content=content,
        claims=claims,
        citations=section_citations,
    )
    return section, usage


def _build_claims(raw_claims: Any, cite_map: dict[str, Citation]) -> list[Claim]:
    claims: list[Claim] = []
    if not isinstance(raw_claims, list):
        return claims
    for item in raw_claims:
        if not isinstance(item, dict):
            continue
        statement = str(item.get("statement") or "").strip()
        if not statement:
            continue
        level = _coerce_level(item.get("evidence_level"))
        citations = _resolve_ids(
            item.get("citation_ids") or item.get("citations"), cite_map
        )
        # An uncited "verified fact" cannot be verified — downgrade honestly.
        if level == EvidenceLevel.verified_fact and not citations:
            level = EvidenceLevel.reasonable_inference
        conf = item.get("confidence")
        if not isinstance(conf, (int, float)):
            conf = confidence.claim_base_confidence(level)
        conf = max(0.0, min(1.0, float(conf)))
        claims.append(
            Claim(
                statement=statement,
                evidence_level=level,
                citations=citations,
                confidence=conf,
            )
        )
    return claims


def _coerce_level(value: Any) -> EvidenceLevel:
    if isinstance(value, str):
        key = value.strip().lower().replace(" ", "_").replace("-", "_")
        try:
            return EvidenceLevel(key)
        except ValueError:
            pass
    return EvidenceLevel.open_assumption


def _resolve_ids(ids: Any, cite_map: dict[str, Citation]) -> list[Citation]:
    if not isinstance(ids, list):
        return []
    out: list[Citation] = []
    seen: set[str] = set()
    for cid in ids:
        if isinstance(cid, str) and cid in cite_map and cid not in seen:
            seen.add(cid)
            out.append(cite_map[cid])
    return out


def _citations_from_text(text: str, cite_map: dict[str, Citation]) -> list[Citation]:
    ids = _CITE_INLINE_RE.findall(text or "")
    return _resolve_ids(ids, cite_map)


def _collect_section_citations(
    claims: Sequence[Claim],
    content: str,
    cite_map: dict[str, Citation],
) -> list[Citation]:
    """Deduplicated union of claim citations plus any inline markers in content."""
    out: list[Citation] = []
    seen: set[str] = set()

    def _add(citation: Citation) -> None:
        key = citation.chunk_id or f"{citation.document_id}:{citation.page}:{citation.snippet[:40]}"
        if key not in seen:
            seen.add(key)
            out.append(citation)

    for claim in claims:
        for citation in claim.citations:
            _add(citation)
    for citation in _citations_from_text(content, cite_map):
        _add(citation)
    return out
