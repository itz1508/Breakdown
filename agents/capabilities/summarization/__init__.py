"""Provenance-preserving, lossy context summarization."""

from .contracts import (
    SessionEvent,
    SessionSummary,
    SourceAttribution,
    SourceRef,
    SourceSegment,
    SourceSummary,
    SourceSummaryDraft,
    SourceSummaryDraftItem,
    SourceSummaryInput,
    SourceSummaryItem,
    SourceSummaryMetadata,
    SummaryDraft,
    SummaryInput,
    SummaryMetadata,
    SummaryResult,
)
from .summarizer import (
    SessionSummarizer,
    StructuredGenerationRequest,
    SummarizationError,
    draft_schema,
    source_draft_schema,
)

__all__ = [
    "SessionEvent",
    "SessionSummarizer",
    "SessionSummary",
    "SourceAttribution",
    "SourceRef",
    "SourceSegment",
    "SourceSummary",
    "SourceSummaryDraft",
    "SourceSummaryDraftItem",
    "SourceSummaryInput",
    "SourceSummaryItem",
    "SourceSummaryMetadata",
    "StructuredGenerationRequest",
    "SummarizationError",
    "SummaryDraft",
    "SummaryInput",
    "SummaryMetadata",
    "SummaryResult",
    "draft_schema",
    "source_draft_schema",
]
