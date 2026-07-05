"""LLM package: provider client, prompt library, evidence-labeled section
generation, grounded chat answering, and confidence scoring.

Binding contract for the rest of the app::

    from app.services.llm import create_llm_service
    llm = create_llm_service()  # -> LLMService

``ANTHROPIC_API_KEY`` selects the real Anthropic client; when unset a
deterministic offline MockClient is used so the platform runs without network.
"""

from __future__ import annotations

from .client import AnthropicClient, LLMClient, MockClient, estimate_cost
from .service import DefaultLLMService, create_llm_service

__all__ = [
    "create_llm_service",
    "DefaultLLMService",
    "LLMClient",
    "AnthropicClient",
    "MockClient",
    "estimate_cost",
]
