"""Shared FastAPI dependencies for the route layer."""

from __future__ import annotations

from typing import AsyncIterator

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import Settings, get_settings
from ..core.container import Container, get_container
from ..core.observability import MetricsRegistry, get_metrics
from ..db.base import get_session


async def db_session() -> AsyncIterator[AsyncSession]:
    """Yield a transactional async DB session."""
    async for session in get_session():
        yield session


def container() -> Container:
    """Return the service container singleton."""
    return get_container()


def settings() -> Settings:
    """Return the settings singleton."""
    return get_settings()


def metrics() -> MetricsRegistry:
    """Return the metrics registry singleton."""
    return get_metrics()


__all__ = ["db_session", "container", "settings", "metrics", "Depends"]
