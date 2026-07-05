"""Aggregate API router for the 7 backend endpoints.

POST /upload, POST /chat, POST /analyze, GET /report/{id},
POST /export/pdf, GET /health, GET /metrics.
"""

from __future__ import annotations

from fastapi import APIRouter

from . import analyze, chat, report, system, upload

api_router = APIRouter()
api_router.include_router(upload.router)
api_router.include_router(chat.router)
api_router.include_router(analyze.router)
api_router.include_router(report.router)
api_router.include_router(system.router)

__all__ = ["api_router"]
