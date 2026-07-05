"""FastAPI application assembly (ASGI entrypoint: ``app.main:app``).

Wires together the pieces the implementation agents built independently:
- structured JSON logging (``core.logging``),
- the seven API routes (``api.routes`` aggregate router, mounted at root so
  paths are ``/upload``, ``/chat``, ``/analyze``, ``/report/{id}``,
  ``/export/pdf``, ``/health``, ``/metrics`` — the frontend's ``/api`` prefix is
  stripped by the Vite dev proxy / ingress),
- CORS for the configured frontend origins,
- request-timing middleware feeding the observability registry,
- lazy DB schema creation on startup and engine disposal on shutdown.

Service construction stays lazy (see ``core.container``): a partially available
service tree still lets the app boot and serve ``/health``, with unavailable
dependencies surfaced per-endpoint as 503s rather than crashing startup.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api.routes import api_router
from .core.config import get_settings
from .core.container import ServiceUnavailableError
from .core.logging import configure_logging, get_logger
from .core.observability import MetricsMiddleware
from .db.base import dispose_db, init_db

settings = get_settings()
configure_logging("DEBUG" if settings.debug else "INFO")
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Create the schema on startup; dispose the engine on shutdown.

    Schema creation is best-effort: a DB that is unreachable at boot must not
    stop the service from starting and reporting its own health.
    """
    logger.info("Starting %s v%s (%s)", settings.app_name, settings.version, settings.environment)
    try:
        await init_db()
    except Exception:  # noqa: BLE001 - degrade, don't crash the process
        logger.exception("Database schema initialization failed; continuing")
    try:
        yield
    finally:
        await dispose_db()
        logger.info("Shutdown complete")


app = FastAPI(
    title=settings.app_name,
    version=settings.version,
    description=(
        "Evidence-based investment due diligence over a virtual data room: "
        "ingestion, hybrid RAG, financial and risk analysis, and IC reporting."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Process-Time-ms"],
)
app.add_middleware(MetricsMiddleware)


@app.exception_handler(ServiceUnavailableError)
async def _service_unavailable_handler(
    _: Request, exc: ServiceUnavailableError
) -> JSONResponse:
    """Map an unbuildable service dependency to a clean 503 envelope."""
    logger.error("Service unavailable: %s", exc)
    return JSONResponse(
        status_code=503,
        content={"detail": str(exc), "service": exc.service},
    )


app.include_router(api_router)


@app.get("/", tags=["system"], include_in_schema=False)
async def root() -> dict[str, str]:
    """Minimal service descriptor for humans hitting the bare host."""
    return {
        "service": settings.app_name,
        "version": settings.version,
        "docs": "/docs",
        "health": "/health",
    }
