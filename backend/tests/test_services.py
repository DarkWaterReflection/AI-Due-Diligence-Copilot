"""Unit tests for self-contained service units.

These isolate behaviour that the API E2E test exercises only indirectly: the
LLM service + cost accounting, the offline embedding fallback's similarity
signal, and the three report exporters rendering an ``InvestmentReport``.
"""

from __future__ import annotations

import math

import pytest


# --- LLM service ------------------------------------------------------------


async def test_llm_service_completes_offline():
    from app.models.api import UsageStats
    from app.services.llm import create_llm_service

    svc = create_llm_service()  # no API key -> MockClient
    text, usage = await svc.complete("Summarize the data room.")
    assert isinstance(text, str) and text
    assert isinstance(usage, UsageStats)
    assert usage.input_tokens > 0
    assert usage.total_tokens == usage.input_tokens + usage.output_tokens


def test_estimate_cost_is_monotonic_and_nonnegative():
    from app.services.llm import estimate_cost

    cheap = estimate_cost("claude-haiku-4-5", 1000, 1000)
    dear = estimate_cost("claude-opus-4-8", 1000, 1000)
    assert 0 <= cheap < dear
    # Unknown model falls back to a mid-tier price rather than crashing.
    assert estimate_cost("unknown-model", 1000, 0) > 0


# --- Embedding fallback -----------------------------------------------------


def test_hashing_embedder_similarity_signal():
    from app.services.rag.embeddings import Embedder

    emb = Embedder(model_name="unavailable-model-forces-fallback")
    # Force the fallback path deterministically.
    emb._fallback = True
    emb._initialized = True

    a = emb.embed_query("revenue growth and gross margin")
    b = emb.embed_query("revenue growth and gross margins")
    c = emb.embed_query("supplier concentration and litigation risk")

    def cos(x, y):
        return sum(i * j for i, j in zip(x, y))

    # Vectors are L2-normalised, so dot == cosine. Near-duplicate text should
    # score higher than unrelated text.
    assert len(a) == emb.dim
    assert math.isclose(math.sqrt(sum(v * v for v in a)), 1.0, rel_tol=1e-6)
    assert cos(a, b) > cos(a, c)


# --- Report exporters -------------------------------------------------------


def _sample_report():
    from app.models.report import (
        ExportFormat,
        InvestmentReport,
        ReportSection,
        ReportSectionName,
    )

    sections = [
        ReportSection(
            name=ReportSectionName.executive_summary,
            heading="Executive Summary",
            content="Acme shows strong ARR growth.\n\n- Revenue up 133%\n- Margin 72%",
            order=1,
        ),
        ReportSection(
            name=ReportSectionName.key_risks,
            heading="Key Risks",
            content="| Risk | Severity |\n| --- | --- |\n| Supplier concentration | High |",
            order=2,
        ),
    ]
    return InvestmentReport(
        company_name="Acme Robotics", title="Acme Robotics — IC Report", sections=sections
    ), ExportFormat


def test_exporter_factory_covers_all_formats():
    from app.models.report import ExportFormat
    from app.services.report import create_report_exporters

    exporters = create_report_exporters()
    for fmt in ExportFormat:
        assert any(e.supports(fmt) for e in exporters), f"no exporter for {fmt}"


async def test_markdown_export():
    from app.services.report import create_report_exporters

    report, ExportFormat = _sample_report()
    exporter = next(e for e in create_report_exporters() if e.supports(ExportFormat.markdown))
    content, filename = await exporter.export(report, ExportFormat.markdown)
    text = content.decode("utf-8")
    assert filename.endswith(".md")
    assert "Acme Robotics" in text
    assert "Executive Summary" in text
    assert "Key Risks" in text


async def test_html_export():
    from app.services.report import create_report_exporters

    report, ExportFormat = _sample_report()
    exporter = next(e for e in create_report_exporters() if e.supports(ExportFormat.html))
    content, filename = await exporter.export(report, ExportFormat.html)
    html = content.decode("utf-8")
    assert filename.endswith(".html")
    assert html.lstrip().lower().startswith("<!doctype")
    # The markdown table should have become a real HTML table.
    assert "<table>" in html


async def test_pdf_export():
    from app.services.report import create_report_exporters

    report, ExportFormat = _sample_report()
    exporter = next(e for e in create_report_exporters() if e.supports(ExportFormat.pdf))
    content, filename = await exporter.export(report, ExportFormat.pdf)
    assert filename.endswith(".pdf")
    assert content[:4] == b"%PDF"
    assert len(content) > 1000
