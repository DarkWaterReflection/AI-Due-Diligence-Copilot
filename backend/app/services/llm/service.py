"""LLMService assembly.

Wires the low-level :class:`LLMClient` transport together with the prompt,
section-generation and chat helpers into the :class:`LLMService` contract the
rest of the application depends on.

``create_llm_service`` selects the real :class:`AnthropicClient` when
``ANTHROPIC_API_KEY`` is set, and otherwise falls back to the deterministic
offline :class:`MockClient` so the whole platform (and the test suite) runs
without an API key or network access. Environment is read directly here — this
package must not import from ``app.core``.
"""

from __future__ import annotations

import logging
import os
from typing import Optional, Sequence

from ...models.analysis import AnalysisSection
from ...models.api import UsageStats
from ...models.chat import ChatMessage, ChatResponse
from ...models.chunk import RetrievalResult
from ..interfaces import LLMService
from . import chat as chat_mod
from . import sections as sections_mod
from .client import (
    DEFAULT_MODEL,
    KIND_RAW,
    AnthropicClient,
    LLMClient,
    MockClient,
)

logger = logging.getLogger(__name__)


class DefaultLLMService(LLMService):
    """LLMService implementation delegating to an :class:`LLMClient`."""

    def __init__(self, client: LLMClient) -> None:
        self._client = client

    @property
    def model(self) -> str:
        return self._client.model

    async def complete(
        self,
        prompt: str,
        system: Optional[str] = None,
        max_tokens: int = 1024,
        temperature: float = 0.2,
    ) -> tuple[str, UsageStats]:
        return await self._client.generate(
            system=system,
            prompt=prompt,
            max_tokens=max_tokens,
            temperature=temperature,
            kind=KIND_RAW,
        )

    async def generate_section(
        self,
        section_name: str,
        context: Sequence[RetrievalResult],
        instructions: Optional[str] = None,
    ) -> tuple[AnalysisSection, UsageStats]:
        return await sections_mod.generate_section(
            self._client, section_name, context, instructions
        )

    async def answer_question(
        self,
        question: str,
        context: Sequence[RetrievalResult],
        history: Optional[Sequence[ChatMessage]] = None,
    ) -> tuple[ChatResponse, UsageStats]:
        return await chat_mod.answer_question(
            self._client, question, context, history
        )


def create_llm_service() -> LLMService:
    """Build the default LLM service from environment configuration."""
    model = os.getenv("ANTHROPIC_MODEL", "").strip() or DEFAULT_MODEL
    api_key = os.getenv("ANTHROPIC_API_KEY", "").strip()

    client: LLMClient
    if api_key:
        try:
            client = AnthropicClient(api_key=api_key, model=model)
            logger.info("LLMService using AnthropicClient (model=%s)", model)
        except Exception as exc:  # noqa: BLE001 - fall back rather than fail boot
            logger.warning(
                "Anthropic client init failed (%s); using offline MockClient.", exc
            )
            client = MockClient(model=model)
    else:
        logger.info("ANTHROPIC_API_KEY unset; using deterministic offline MockClient.")
        client = MockClient(model=model)

    return DefaultLLMService(client)
