"""Interactive chat models.

Conversational Q&A over the data room. Every assistant answer carries the
citations that ground it. Pydantic v2.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Optional
from uuid import uuid4

from pydantic import BaseModel, Field

from .chunk import Citation


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _new_id() -> str:
    return uuid4().hex


class ChatRole(str, Enum):
    user = "user"
    assistant = "assistant"
    system = "system"


class ChatMessage(BaseModel):
    """A single turn in a conversation."""

    id: str = Field(default_factory=_new_id)
    role: ChatRole
    content: str
    citations: list[Citation] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=_utcnow)


class ChatRequest(BaseModel):
    """Inbound chat query over the data room."""

    session_id: Optional[str] = Field(
        default=None, description="Analysis/session identifier scoping the data room."
    )
    message: str
    history: list[ChatMessage] = Field(
        default_factory=list, description="Prior turns for context."
    )
    top_k: int = Field(default=8, ge=1, le=50)


class ChatResponse(BaseModel):
    """Grounded answer to a chat query."""

    answer: str
    citations: list[Citation] = Field(default_factory=list)
    session_id: Optional[str] = None
    message_id: str = Field(default_factory=_new_id)
