"""Missing-information detection package: identifies data-room gaps and produces
a prioritized diligence request / question list.

Binding contract for the rest of the app::

    from app.services.missing_info import create_missing_info_detector
    detector = create_missing_info_detector(llm)  # -> MissingInfoDetector
"""

from __future__ import annotations

from ..interfaces import LLMService, MissingInfoDetector
from .detector import ChecklistMissingInfoDetector

__all__ = [
    "create_missing_info_detector",
    "ChecklistMissingInfoDetector",
]


def create_missing_info_detector(llm: LLMService) -> MissingInfoDetector:
    """Construct the default checklist-driven missing-info detector.

    Args:
        llm: LLM client used to refine generated diligence questions.
    """
    return ChecklistMissingInfoDetector(llm)
