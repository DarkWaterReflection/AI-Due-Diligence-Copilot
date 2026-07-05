"""Grounded chat answering over the data room.

``answer_question`` builds a numbered evidence block from retrieved context,
answers with a refuse-to-speculate instruction, and resolves cited chunk ids
back into ``Citation`` objects. Returns a ``ChatResponse`` plus ``UsageStats``.
"""

from __future__ import annotations

from typing import Optional, Sequence

from ...models.api import UsageStats
from ...models.chat import ChatMessage, ChatResponse
from ...models.chunk import Citation, RetrievalResult
from . import prompts
from .client import KIND_CHAT, LLMClient
from .sections import (
    _CITE_INLINE_RE,
    _resolve_ids,
    build_context_block,
    parse_json,
)


async def answer_question(
    client: LLMClient,
    question: str,
    context: Sequence[RetrievalResult],
    history: Optional[Sequence[ChatMessage]] = None,
    *,
    session_id: Optional[str] = None,
    max_tokens: int = 1200,
) -> tuple[ChatResponse, UsageStats]:
    """Answer a data-room question grounded in retrieved context with citations."""
    context_block, cite_map = build_context_block(context)
    prompt = prompts.build_chat_prompt(question, context_block, history)
    text, usage = await client.generate(
        system=prompts.CHAT_SYSTEM_PROMPT,
        prompt=prompt,
        max_tokens=max_tokens,
        temperature=0.2,
        kind=KIND_CHAT,
    )

    data = parse_json(text)
    if data is not None:
        answer = str(data.get("answer") or "").strip() or text.strip()
        citations = _resolve_ids(
            data.get("citation_ids") or data.get("citations"), cite_map
        )
        # Fall back to inline markers if the model listed none explicitly.
        if not citations:
            citations = _citations_from_answer(answer, cite_map)
    else:
        # Degrade gracefully: keep the raw text, recover any inline citations.
        answer = text.strip()
        citations = _citations_from_answer(answer, cite_map)

    response = ChatResponse(answer=answer, citations=citations, session_id=session_id)
    return response, usage


def _citations_from_answer(
    answer: str, cite_map: dict[str, Citation]
) -> list[Citation]:
    ids = _CITE_INLINE_RE.findall(answer or "")
    return _resolve_ids(ids, cite_map)
