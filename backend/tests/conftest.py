"""Shared pytest fixtures.

Every test runs fully offline and deterministically:
- ``ANTHROPIC_API_KEY`` is forced empty so the LLM layer uses the MockClient.
- ``QDRANT_URL`` is empty so RAG uses the in-memory vector store.
- ``DATABASE_URL`` points at a throwaway temp SQLite file, isolated per session.

These are set *before* the app (and its cached ``Settings``) are imported.
"""

from __future__ import annotations

import os
import tempfile
import uuid
from pathlib import Path
from typing import Iterator

import pytest

# --- Environment must be set before importing the app / settings -------------
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ.setdefault("QDRANT_URL", "")
_TMP_DB = Path(tempfile.gettempdir()) / f"dd_test_{uuid.uuid4().hex}.db"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_TMP_DB.as_posix()}"


SAMPLE_DATAROOM = b"""# Acme Robotics - Series A Data Room

## Financials
Revenue 2023: $4.2M
Revenue 2022: $1.8M
ARR: $5.0M
Gross Margin: 72%
Monthly Burn: $320,000
Cash on hand: $6.4M

## Customers
Top customer accounts for 38% of revenue. 120 enterprise logos.
Net revenue retention: 118%. Churn: 6% annual.

## Team
45 employees, up from 20 last year. Founders ex-Google, ex-Tesla.

## Risks
Single supplier for LIDAR units. Pending patent litigation with a competitor.
"""


@pytest.fixture(scope="session")
def client() -> Iterator["object"]:
    """A FastAPI TestClient with startup/shutdown lifespan run."""
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c

    try:
        _TMP_DB.unlink(missing_ok=True)
    except OSError:
        pass


@pytest.fixture
def sample_file() -> tuple[str, bytes, str]:
    """A single markdown data-room file tuple: (filename, bytes, mime)."""
    return ("acme_dataroom.md", SAMPLE_DATAROOM, "text/markdown")


@pytest.fixture(scope="session")
def analyzed_session(client) -> dict:
    """Upload the sample data room and run a full analysis once per session.

    Returns ``{"session_id": ..., "report_id": ..., "analysis": {...}}`` for
    reuse across the report/export/chat tests (analysis is the slow step).
    """
    files = [("files", ("acme_dataroom.md", SAMPLE_DATAROOM, "text/markdown"))]
    up = client.post("/upload", files=files)
    assert up.status_code == 200, up.text
    session_id = up.json()["session_id"]

    an = client.post(
        "/analyze", json={"session_id": session_id, "company_name": "Acme Robotics"}
    )
    assert an.status_code == 200, an.text
    body = an.json()
    return {
        "session_id": session_id,
        "report_id": body["report_id"],
        "analysis": body["analysis"],
    }
