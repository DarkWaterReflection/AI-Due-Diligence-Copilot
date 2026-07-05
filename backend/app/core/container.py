"""Dependency wiring / service container.

Constructs and caches the service singletons the API layer depends on. Service
factories live in each service package's ``__init__`` and are built in parallel
by other agents, so every import here is lazy (inside the accessor) to keep app
startup resilient to a partially-implemented service tree: a missing or broken
service surfaces only when an endpoint that needs it is called, not at boot.

Accessors raise ``ServiceUnavailableError`` when a service cannot be built; the
route layer maps that to a 503 JSON error.
"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Any, Optional

from .config import Settings, get_settings
from .logging import get_logger

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ..services.interfaces import (
        FinancialAnalyzer,
        IngestionPipeline,
        LLMService,
        MissingInfoDetector,
        RAGService,
        ReportExporter,
        ReportGenerator,
        RiskAnalyzer,
    )

logger = get_logger(__name__)


class ServiceUnavailableError(RuntimeError):
    """Raised when a required service dependency cannot be constructed."""

    def __init__(self, service: str, cause: Exception) -> None:
        super().__init__(f"Service '{service}' is unavailable: {cause}")
        self.service = service
        self.cause = cause


class Container:
    """Lazily builds and caches process-wide service singletons."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self._settings = settings or get_settings()
        self._lock = threading.Lock()
        self._cache: dict[str, Any] = {}

    @property
    def settings(self) -> Settings:
        return self._settings

    def _get_or_build(self, key: str, builder) -> Any:
        if key in self._cache:
            return self._cache[key]
        with self._lock:
            if key in self._cache:
                return self._cache[key]
            try:
                instance = builder()
            except ServiceUnavailableError:
                raise
            except Exception as exc:  # noqa: BLE001 - surfaced as 503 by routes
                logger.exception("Failed to build service '%s'", key)
                raise ServiceUnavailableError(key, exc) from exc
            self._cache[key] = instance
            return instance

    # --- Service accessors ---------------------------------------------------

    def rag(self) -> "RAGService":
        def build() -> "RAGService":
            from ..services.rag import create_rag_service

            return create_rag_service()

        return self._get_or_build("rag", build)

    def llm(self) -> "LLMService":
        def build() -> "LLMService":
            from ..services.llm import create_llm_service

            return create_llm_service()

        return self._get_or_build("llm", build)

    def ingestion(self) -> "IngestionPipeline":
        def build() -> "IngestionPipeline":
            from ..services.ingestion import create_ingestion_pipeline

            return create_ingestion_pipeline(self.rag())

        return self._get_or_build("ingestion", build)

    def financial(self) -> "FinancialAnalyzer":
        def build() -> "FinancialAnalyzer":
            from ..services.financial import create_financial_analyzer

            return create_financial_analyzer(self.llm())

        return self._get_or_build("financial", build)

    def risk(self) -> "RiskAnalyzer":
        def build() -> "RiskAnalyzer":
            from ..services.risk import create_risk_analyzer

            return create_risk_analyzer(self.llm(), self.rag())

        return self._get_or_build("risk", build)

    def missing_info(self) -> "MissingInfoDetector":
        def build() -> "MissingInfoDetector":
            from ..services.missing_info import create_missing_info_detector

            return create_missing_info_detector(self.llm())

        return self._get_or_build("missing_info", build)

    def report_generator(self) -> "ReportGenerator":
        def build() -> "ReportGenerator":
            from ..services.report import create_report_generator

            return create_report_generator(self.llm())

        return self._get_or_build("report_generator", build)

    def report_exporters(self) -> "list[ReportExporter]":
        def build() -> "list[ReportExporter]":
            from ..services.report import create_report_exporters

            return list(create_report_exporters())

        return self._get_or_build("report_exporters", build)

    def exporter_for(self, fmt) -> "ReportExporter":
        """Return the first exporter that supports ``fmt``."""
        for exporter in self.report_exporters():
            if exporter.supports(fmt):
                return exporter
        raise ServiceUnavailableError(
            "report_exporter", RuntimeError(f"no exporter for format '{fmt}'")
        )


_container: Optional[Container] = None
_container_lock = threading.Lock()


def get_container() -> Container:
    """Return the process-wide service container singleton."""
    global _container
    if _container is None:
        with _container_lock:
            if _container is None:
                _container = Container()
    return _container
