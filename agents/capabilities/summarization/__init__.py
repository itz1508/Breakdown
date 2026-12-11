"""Provenance-preserving, lossy context summarization."""

from .contracts import (
    SessionEvent,
    SessionSummary,
    SummaryDraft,
    SummaryInput,
    SummaryMetadata,
    SummaryResult,
)
from .summarizer import SessionSummarizer, SummarizationError

__all__ = [
    "SessionEvent",
    "SessionSummarizer",
    "SessionSummary",
    "SummarizationError",
    "SummaryDraft",
    "SummaryInput",
    "SummaryMetadata",
    "SummaryResult",
]
