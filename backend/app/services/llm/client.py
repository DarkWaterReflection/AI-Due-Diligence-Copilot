"""Anthropic client wrapper and offline mock, with token/cost accounting.

This module owns the low-level transport for the LLM layer. Two implementations
of :class:`LLMClient` are provided:

* :class:`AnthropicClient` — wraps the async Anthropic SDK with tenacity retry
  (exponential backoff on rate-limit / overload / transient network errors) and
  emits a :class:`UsageStats` for every call.
* :class:`MockClient` — a deterministic, fully offline fallback that returns
  canned JSON so the whole platform (and the test suite) runs without an API
  key or network access. Selected automatically by ``create_llm_service`` when
  ``ANTHROPIC_API_KEY`` is unset.

Environment is read directly (per the service contract): ``ANTHROPIC_API_KEY``
and ``ANTHROPIC_MODEL``. This package must not import from ``app.core``.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from abc import ABC, abstractmethod
from typing import Optional

from ...models.api import UsageStats

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-sonnet-5"

# Per-model USD price per 1,000,000 tokens as (input, output).
# ESTIMATES ONLY — surfaced for observability/cost display, never for billing.
# Sticker prices current as of 2026-07. We deliberately encode the standard
# (not introductory/promotional) rates so cost is over- rather than
# under-estimated. Update alongside the provider's published pricing.
PRICING: dict[str, tuple[float, float]] = {
    "claude-fable-5": (10.0, 50.0),
    "claude-mythos-5": (10.0, 50.0),
    "claude-opus-4-8": (5.0, 25.0),
    "claude-opus-4-7": (5.0, 25.0),
    "claude-opus-4-6": (5.0, 25.0),
    "claude-opus-4-5": (5.0, 25.0),
    "claude-sonnet-5": (3.0, 15.0),
    "claude-sonnet-4-6": (3.0, 15.0),
    "claude-sonnet-4-5": (3.0, 15.0),
    "claude-haiku-4-5": (1.0, 5.0),
}
# Used when a model id is unknown; mid-tier so estimates stay in the right ballpark.
_FALLBACK_PRICE = (3.0, 15.0)

# Models that reject non-default sampling params (temperature/top_p/top_k) with
# an HTTP 400. For these we omit ``temperature`` from the request entirely and
# steer via prompting instead.
_REJECT_SAMPLING = {
    "claude-fable-5",
    "claude-mythos-5",
    "claude-opus-4-8",
    "claude-opus-4-7",
    "claude-sonnet-5",
}

# Recognised request "kinds" — a hint the mock uses to pick canned output.
KIND_RAW = "raw"
KIND_SECTION = "section"
KIND_CHAT = "chat"


def estimate_cost(model: Optional[str], input_tokens: int, output_tokens: int) -> float:
    """Estimated USD cost for a call. Clearly an estimate (see :data:`PRICING`)."""
    inp, out = PRICING.get(model or "", _FALLBACK_PRICE)
    return round(
        (input_tokens / 1_000_000.0) * inp + (output_tokens / 1_000_000.0) * out, 6
    )


class LLMClient(ABC):
    """Low-level completion transport. One text-in / text-out call with usage."""

    model: str

    @abstractmethod
    async def generate(
        self,
        *,
        system: Optional[str],
        prompt: str,
        max_tokens: int = 1024,
        temperature: float = 0.2,
        kind: str = KIND_RAW,
    ) -> tuple[str, UsageStats]:
        """Return ``(text, usage)``. ``kind`` is a hint for the offline mock."""


class AnthropicClient(LLMClient):
    """Async Anthropic SDK wrapper with retry and per-call usage accounting."""

    def __init__(self, api_key: str, model: str = DEFAULT_MODEL) -> None:
        import anthropic  # lazy — keeps the mock importable without the SDK

        self.model = model
        self._anthropic = anthropic
        self._client = anthropic.AsyncAnthropic(api_key=api_key)
        # Exceptions worth retrying: rate limits, provider overload / 5xx, and
        # transient connection/timeout failures.
        self._retry_exc: tuple[type[BaseException], ...] = (
            anthropic.RateLimitError,
            anthropic.InternalServerError,
            anthropic.APITimeoutError,
            anthropic.APIConnectionError,
        )

    async def generate(
        self,
        *,
        system: Optional[str],
        prompt: str,
        max_tokens: int = 1024,
        temperature: float = 0.2,
        kind: str = KIND_RAW,
    ) -> tuple[str, UsageStats]:
        from tenacity import (
            AsyncRetrying,
            before_sleep_log,
            retry_if_exception_type,
            stop_after_attempt,
            wait_random_exponential,
        )

        create_kwargs: dict = {
            "model": self.model,
            "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }
        if system:
            create_kwargs["system"] = system
        # Only send temperature to models that accept a non-default value.
        if self.model not in _REJECT_SAMPLING:
            create_kwargs["temperature"] = temperature

        started = time.perf_counter()
        response = None
        retrying = AsyncRetrying(
            retry=retry_if_exception_type(self._retry_exc),
            wait=wait_random_exponential(multiplier=1.0, max=30.0),
            stop=stop_after_attempt(5),
            before_sleep=before_sleep_log(logger, logging.WARNING),
            reraise=True,
        )
        async for attempt in retrying:
            with attempt:
                response = await self._client.messages.create(**create_kwargs)
        latency_ms = (time.perf_counter() - started) * 1000.0

        text = self._extract_text(response)
        in_tok = getattr(response.usage, "input_tokens", 0) or 0
        out_tok = getattr(response.usage, "output_tokens", 0) or 0
        usage = UsageStats(
            input_tokens=in_tok,
            output_tokens=out_tok,
            total_tokens=in_tok + out_tok,
            estimated_cost_usd=estimate_cost(self.model, in_tok, out_tok),
            latency_ms=round(latency_ms, 2),
            model=self.model,
        )
        return text, usage

    @staticmethod
    def _extract_text(response) -> str:
        """Concatenate text blocks, ignoring thinking/tool blocks."""
        parts: list[str] = []
        for block in getattr(response, "content", []) or []:
            if getattr(block, "type", None) == "text":
                parts.append(getattr(block, "text", "") or "")
        return "".join(parts).strip()


class MockClient(LLMClient):
    """Deterministic offline client. Returns canned JSON keyed by ``kind``.

    Citations are grounded by scraping ``[C:chunk_id]`` markers out of the
    prompt so mock output resolves to real chunks in the retrieval context —
    exercising the downstream JSON parsing and citation-mapping code paths.
    """

    _CITE_RE = re.compile(r"\[C:([^\]\s]+)\]")

    def __init__(self, model: str = DEFAULT_MODEL) -> None:
        self.model = model

    async def generate(
        self,
        *,
        system: Optional[str],
        prompt: str,
        max_tokens: int = 1024,
        temperature: float = 0.2,
        kind: str = KIND_RAW,
    ) -> tuple[str, UsageStats]:
        chunk_ids = self._CITE_RE.findall(prompt)
        first = chunk_ids[0] if chunk_ids else None

        if kind == KIND_SECTION:
            text = self._section_json(first)
        elif kind == KIND_CHAT:
            text = self._chat_json(first)
        else:
            text = json.dumps({"result": "mock", "note": "offline MockLLM response"})

        in_tok = max(1, len(prompt) // 4)
        out_tok = max(1, len(text) // 4)
        usage = UsageStats(
            input_tokens=in_tok,
            output_tokens=out_tok,
            total_tokens=in_tok + out_tok,
            estimated_cost_usd=estimate_cost(self.model, in_tok, out_tok),
            latency_ms=0.0,
            model=f"{self.model} (mock)",
        )
        return text, usage

    @staticmethod
    def _section_json(chunk_id: Optional[str]) -> str:
        if chunk_id:
            content = (
                "This section was generated offline by the deterministic MockLLM. "
                f"The data room provides supporting evidence [C:{chunk_id}]."
            )
            claims = [
                {
                    "statement": "The data room contains material relevant to this section.",
                    "evidence_level": "verified_fact",
                    "citation_ids": [chunk_id],
                    "confidence": 0.8,
                },
                {
                    "statement": "The available evidence appears broadly consistent with the thesis.",
                    "evidence_level": "reasonable_inference",
                    "citation_ids": [chunk_id],
                    "confidence": 0.55,
                },
            ]
        else:
            content = (
                "This section was generated offline by the deterministic MockLLM. "
                "No supporting evidence was retrieved from the data room."
            )
            claims = [
                {
                    "statement": "No direct evidence was available for this section.",
                    "evidence_level": "open_assumption",
                    "citation_ids": [],
                    "confidence": 0.3,
                }
            ]
        return json.dumps({"content": content, "claims": claims})

    @staticmethod
    def _chat_json(chunk_id: Optional[str]) -> str:
        if chunk_id:
            return json.dumps(
                {
                    "answer": (
                        "Offline MockLLM answer grounded in the retrieved data room "
                        f"context [C:{chunk_id}]."
                    ),
                    "citation_ids": [chunk_id],
                    "insufficient_evidence": False,
                }
            )
        return json.dumps(
            {
                "answer": (
                    "The data room does not contain enough information to answer this "
                    "question (offline MockLLM)."
                ),
                "citation_ids": [],
                "insufficient_evidence": True,
            }
        )
