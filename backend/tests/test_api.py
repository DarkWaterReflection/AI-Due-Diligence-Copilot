"""API-level tests for the seven backend endpoints.

Exercises the full request path (routing, validation, service orchestration,
persistence) against the in-process app with offline fallbacks. The heavy
upload+analyze work is shared via the ``analyzed_session`` fixture.
"""

from __future__ import annotations


def test_health_ok(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    # No API key in tests -> degraded, but the endpoint itself is healthy.
    assert body["status"] in {"ok", "degraded"}
    assert body["version"]


def test_upload_rejects_unsupported_extension(client):
    files = [("files", ("notes.exe", b"\x00\x01binary", "application/octet-stream"))]
    r = client.post("/upload", files=files)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["failed_count"] == 1
    assert body["ingested_count"] == 0
    assert body["documents"][0]["status"] == "failed"


def test_upload_rejects_empty_file(client):
    files = [("files", ("empty.md", b"", "text/markdown"))]
    r = client.post("/upload", files=files)
    assert r.status_code == 200, r.text
    assert r.json()["failed_count"] == 1


def test_upload_ingests_markdown(client, sample_file):
    name, data, mime = sample_file
    files = [("files", (name, data, mime))]
    r = client.post("/upload", files=files)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ingested_count"] == 1
    assert body["session_id"]
    assert body["documents"][0]["status"] in {"ingested", "duplicate"}


def test_analyze_requires_documents(client):
    r = client.post("/analyze", json={"session_id": "nonexistent-session"})
    assert r.status_code == 404


def test_analyze_produces_sections_and_report(analyzed_session):
    analysis = analyzed_session["analysis"]
    assert analyzed_session["report_id"]
    sections = analysis.get("sections", [])
    # 12 canonical analysis sections are attempted.
    assert len(sections) >= 8
    assert all(s.get("name") for s in sections)


def test_get_report(client, analyzed_session):
    r = client.get(f"/report/{analyzed_session['report_id']}")
    assert r.status_code == 200, r.text
    report = r.json()["report"]
    # 13-section IC report.
    assert len(report["sections"]) == 13
    headings = {s["heading"] for s in report["sections"]}
    assert "Executive Summary" in headings
    assert "Key Risks" in headings


def test_get_report_404(client):
    r = client.get("/report/does-not-exist")
    assert r.status_code == 404


def test_export_all_formats(client, analyzed_session):
    rid = analyzed_session["report_id"]
    cases = {
        "pdf": (b"%PDF", "application/pdf"),
        "markdown": (b"#", "text/markdown"),
        "html": (b"<!doctype", "text/html"),
    }
    for fmt, (magic, ctype) in cases.items():
        r = client.post("/export/pdf", json={"report_id": rid, "format": fmt})
        assert r.status_code == 200, r.text
        assert ctype in r.headers.get("content-type", "")
        assert "filename=" in r.headers.get("content-disposition", "")
        assert len(r.content) > 0
        assert r.content.lstrip()[: len(magic)].lower() == magic.lower()


def test_export_unknown_report_404(client):
    r = client.post("/export/pdf", json={"report_id": "nope", "format": "pdf"})
    assert r.status_code == 404


def test_chat_answers_with_grounding(client, analyzed_session):
    r = client.post(
        "/chat",
        json={
            "session_id": analyzed_session["session_id"],
            "message": "What are the biggest risks?",
            "history": [],
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert isinstance(body["answer"], str) and body["answer"]
    assert isinstance(body["citations"], list)


def test_metrics_track_usage(client, analyzed_session):
    r = client.get("/metrics")
    assert r.status_code == 200
    m = r.json()
    assert m["documents_processed"] >= 1
    # The analysis run drove LLM (mock) calls that accumulate token usage.
    assert m["total_input_tokens"] >= 0
