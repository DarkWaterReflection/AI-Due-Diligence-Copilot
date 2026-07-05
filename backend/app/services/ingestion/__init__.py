"""Ingestion package: orchestrates raw upload -> parse -> metadata/entities ->
dedup/version -> cross-link -> index.

Binding contract for the rest of the app::

    from app.services.ingestion import create_ingestion_pipeline
    pipeline = create_ingestion_pipeline(rag)  # -> IngestionPipeline

Format parsers live in the ``parsers`` sub-package (owned separately) and are
discovered lazily by the pipeline, so importing this package never requires the
optional parser dependencies.
"""

from __future__ import annotations

from .pipeline import DefaultIngestionPipeline, create_ingestion_pipeline

__all__ = [
    "create_ingestion_pipeline",
    "DefaultIngestionPipeline",
]
