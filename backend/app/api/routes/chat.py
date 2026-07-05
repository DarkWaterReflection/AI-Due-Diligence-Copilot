"""POST /chat — grounded conversational Q&A over the data room.

Retrieves supporting context with hybrid (dense + BM25) search, then asks the
LLM to answer with citations. Retrieval and LLM latency plus token usage are
recorded for observability.
"""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException, status

from ...core.container import Container, ServiceUnavailableError
from ...core.logging import get_logger
from ...core.observability import MetricsRegistry
from ...models.chat import ChatRequest, ChatResponse
from ..deps import container, metrics

router = APIRouter(tags=["chat"])
logger = get_logger(__name__)


@router.post("/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    box: Container = Depends(container),
    obs: MetricsRegistry = Depends(metrics),
) -> ChatResponse:
    if not request.message or not request.message.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Message is required."
        )
    if not request.session_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="session_id is required to scope the data room.",
        )

    try:
        rag = box.rag()
        llm = box.llm()
    except ServiceUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc

    # --- Retrieval -----------------------------------------------------------
    started = time.perf_counter()
    try:
        results = await rag.hybrid_search(
            request.message, request.session_id, top_k=request.top_k
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("Retrieval failed")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Retrieval error: {exc}",
        ) from exc
    obs.record_retrieval((time.perf_counter() - started) * 1000.0)

    # --- Answer generation ---------------------------------------------------
    try:
        response, usage = await llm.answer_question(
            request.message, results, history=request.history
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("Answer generation failed")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"LLM error: {exc}",
        ) from exc
    obs.record_llm(usage)

    if response.session_id is None:
        response.session_id = request.session_id
    return response
