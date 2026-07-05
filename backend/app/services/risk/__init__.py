"""Risk analysis engine.

Public surface is the :func:`create_risk_analyzer` factory, which wires the
LLM + RAG services into the :class:`LLMRiskAnalyzer` implementation of the
:class:`RiskAnalyzer` contract.
"""

from __future__ import annotations

from ..interfaces import LLMService, RAGService, RiskAnalyzer
from .assessor import LLMRiskAnalyzer
from .signals import RiskSignal, detect_signals

__all__ = [
    "create_risk_analyzer",
    "LLMRiskAnalyzer",
    "RiskSignal",
    "detect_signals",
]


def create_risk_analyzer(llm: LLMService, rag: RAGService) -> RiskAnalyzer:
    """Construct the default risk analyzer.

    Args:
        llm: LLM client used for per-category severity judgement.
        rag: RAG service used to retrieve category-targeted evidence.
    """
    return LLMRiskAnalyzer(llm=llm, rag=rag)
