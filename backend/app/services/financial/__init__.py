"""Financial analysis package: metric extraction + trend analysis.

Binding contract for the rest of the app::

    from app.services.financial import create_financial_analyzer
    analyzer = create_financial_analyzer(llm)  # -> FinancialAnalyzer
"""

from __future__ import annotations

from ..interfaces import FinancialAnalyzer, LLMService
from .extractor import TwoStageFinancialAnalyzer

__all__ = [
    "create_financial_analyzer",
    "TwoStageFinancialAnalyzer",
]


def create_financial_analyzer(llm: LLMService) -> FinancialAnalyzer:
    """Construct the default two-stage financial analyzer.

    Args:
        llm: LLM client used to extract metrics that regex/table parsing misses
            and to compose directional trend commentary.
    """
    return TwoStageFinancialAnalyzer(llm)
