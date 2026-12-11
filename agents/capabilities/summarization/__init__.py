"""Provenance-preserving, lossy context summarization."""

from .contracts import (
    SessionEvent,
    SessionSummary,
    SourceRef,
    SourceSegment,
    SourceSummary,
    SourceSummaryDraft,
    SourceSummaryInput,
    SourceSummaryItem,
    SourceSummaryMetadata,
    SummaryDraft,
    SummaryInput,
    SummaryMetadata,
    SummaryResult,
)
from .summarizer import SessionSummarizer, SummarizationError, source_draft_schema

__all__ = [
    "SessionEvent",
    "SessionSummarizer",
    "SessionSummary",
    "SourceRef",
    "SourceSegment",
    "SourceSummary",
    "SourceSummaryDraft",
    "SourceSummaryInput",
    "SourceSummaryItem",
    "SourceSummaryMetadata",
    "SummarizationError",
    "SummaryDraft",
    "SummaryInput",
    "SummaryMetadata",
    "SummaryResult",
    "source_draft_schema",
]
