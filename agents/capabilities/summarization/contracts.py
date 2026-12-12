"""Contracts for source-grounded summarization, not private reasoning."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _dedupe(values: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return tuple(result)


class SessionEvent(Contract):
    event_id: str = Field(min_length=1)
    sequence: int = Field(ge=1)
    kind: str = Field(min_length=1)
    payload: dict[str, Any]
    authoritative: bool = True


class SummaryInput(Contract):
    run_id: str = Field(min_length=1)
    events: list[SessionEvent] = Field(min_length=1)
    objective: str = Field(min_length=1)
    required_identifiers: dict[str, str] = Field(default_factory=dict)
    previous_summary: SessionSummary | None = None
    max_chars_per_chunk: int = Field(default=12_000, ge=500, le=50_000)
    max_output_chars: int = Field(default=20_000, ge=1_000, le=100_000)
    keep_recent_turns: int = Field(
        default=0, ge=0,
        description="Number of recent events to keep verbatim (not summarized).",
    )
    max_previous_summary_chars: int = Field(
        default=8_000, ge=500, le=50_000,
        description="Bound on the previous summary injected into the prompt.",
    )

    @model_validator(mode="after")
    def validate_range(self) -> SummaryInput:
        sequences = [event.sequence for event in self.events]
        if len(set(sequences)) != len(sequences):
            raise ValueError("summary input sequences must be unique")
        if sequences != sorted(sequences):
            raise ValueError("summary input must preserve event order")
        event_ids = [event.event_id for event in self.events]
        if len(set(event_ids)) != len(event_ids):
            raise ValueError("summary input event_ids must be unique")
        self._validate_tool_pairs()
        return self

    def _validate_tool_pairs(self) -> None:
        pending: set[str] = set()
        for event in self.events:
            invocation_id = event.payload.get("invocation_id")
            if event.kind == "tool_request" and invocation_id:
                if invocation_id in pending:
                    raise ValueError("duplicate open tool invocation")
                pending.add(invocation_id)
            elif event.kind == "tool_result" and invocation_id:
                if invocation_id not in pending:
                    raise ValueError("tool result is separated from its request")
                pending.remove(invocation_id)
        if pending:
            raise ValueError("summary input contains an incomplete tool call/result pair")


class SummaryMetadata(Contract):
    summary_id: str
    run_id: str
    model: str
    input_sha256: str
    output_sha256: str
    first_sequence: int = Field(ge=1)
    last_sequence: int = Field(ge=1)
    source_event_ids: list[str]
    coverage: Literal["complete", "partial"]
    created_at: str
    previous_summary_sha256: str | None = None


class SummaryItem(Contract):
    text: str = Field(min_length=1)
    source_event_ids: list[str] = Field(min_length=1)


class SummaryDraft(Contract):
    objective: str = Field(min_length=1)
    current_state: str = Field(min_length=1)
    validated_findings: list[SummaryItem] = Field(default_factory=list)
    decisions: list[SummaryItem] = Field(default_factory=list)
    completed_actions: list[SummaryItem] = Field(default_factory=list)
    failures: list[SummaryItem] = Field(default_factory=list)
    pending_work: list[SummaryItem] = Field(default_factory=list)
    unresolved_items: list[SummaryItem] = Field(default_factory=list)

    def covered_items(self) -> list[SummaryItem]:
        return [
            *self.validated_findings, *self.decisions, *self.completed_actions,
            *self.failures, *self.pending_work, *self.unresolved_items,
        ]


class SessionSummary(Contract):
    objective: str = Field(min_length=1)
    current_state: str = Field(min_length=1)
    validated_findings: list[SummaryItem] = Field(default_factory=list)
    decisions: list[SummaryItem] = Field(default_factory=list)
    completed_actions: list[SummaryItem] = Field(default_factory=list)
    failures: list[SummaryItem] = Field(default_factory=list)
    pending_work: list[SummaryItem] = Field(default_factory=list)
    exact_identifiers: dict[str, str] = Field(default_factory=dict)
    unresolved_items: list[SummaryItem] = Field(default_factory=list)
    metadata: SummaryMetadata | None = None

    @model_validator(mode="after")
    def validate_sources(self) -> SessionSummary:
        items = [
            *self.validated_findings, *self.decisions, *self.completed_actions,
            *self.failures, *self.pending_work, *self.unresolved_items,
        ]
        allowed = set(self.metadata.source_event_ids) if self.metadata else {
            event_id
            for item in items
            for event_id in item.source_event_ids
        }
        if any(not set(item.source_event_ids).issubset(allowed) for item in items):
            raise ValueError("summary contains a source reference outside its covered events")
        return self

    def covered_items(self) -> list[SummaryItem]:
        return [
            *self.validated_findings, *self.decisions, *self.completed_actions,
            *self.failures, *self.pending_work, *self.unresolved_items,
        ]


class SummaryResult(Contract):
    """Bundle returned by ``SessionSummarizer.summarize``.

    When ``keep_recent_turns > 0``, ``kept_events`` contains the recent events
    that were excluded from summarization and should be re-injected verbatim
    after the summary block.
    """

    summary: SessionSummary
    kept_events: list[SessionEvent] = Field(default_factory=list)


SourceSummaryCategory = Literal[
    "key_fact",
    "requirement",
    "constraint",
    "decision",
    "correction",
    "preference",
    "proposal",
    "factual_claim",
    "open_question",
    "conflict",
    "assumption",
]
SourceLabel = Literal["text", "chat", "message"]
SourceSpeakerRole = Literal["user", "assistant", "tool", "system", "source"]


class SourceRef(Contract):
    source_label: SourceLabel
    source_id: str = Field(min_length=1, max_length=200)
    revision: str | None = Field(default=None, max_length=200)
    location: str | None = Field(default=None, max_length=500)


class SourceSegment(Contract):
    segment_id: str = Field(min_length=1, max_length=200)
    source_ref: SourceRef
    speaker_role: SourceSpeakerRole
    content: str = Field(min_length=1)
    position: int = Field(ge=1)
    timestamp: str | None = None
    tool_call_id: str | None = Field(default=None, max_length=200)
    tool_result_for: str | None = Field(default=None, max_length=200)


class SourceSummaryInput(Contract):
    objective: str = Field(min_length=1)
    source_kind: Literal["selected_conversation", "plain_text"]
    source_container_ref: SourceRef | None = None
    segments: tuple[SourceSegment, ...] = Field(min_length=1)
    required_identifiers: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_segments(self) -> SourceSummaryInput:
        segment_ids = tuple(segment.segment_id for segment in self.segments)
        if len(set(segment_ids)) != len(segment_ids):
            raise ValueError("source summary segment_ids must be unique")
        positions = [segment.position for segment in self.segments]
        if positions != list(range(1, len(self.segments) + 1)):
            raise ValueError("source summary positions must be contiguous and ordered")
        if self.source_kind == "plain_text":
            if self.source_container_ref is not None:
                raise ValueError("plain_text source summaries do not accept a chat container ref")
            if any(segment.source_ref.source_label != "text" for segment in self.segments):
                raise ValueError("plain_text source summaries require text-labeled segments")
            if any(segment.speaker_role != "source" for segment in self.segments):
                raise ValueError("plain_text source summaries accept only source-role segments")
        else:
            if (
                self.source_container_ref is None
                or self.source_container_ref.source_label != "chat"
            ):
                raise ValueError(
                    "selected_conversation source summaries require a chat-labeled container ref",
                )
            if any(segment.source_ref.source_label != "message" for segment in self.segments):
                raise ValueError(
                    "selected_conversation source summaries require message-labeled segments",
                )
            if any(segment.speaker_role == "source" for segment in self.segments):
                raise ValueError(
                    "selected_conversation segments must preserve their original speaker roles",
                )
        call_ids = {
            segment.tool_call_id
            for segment in self.segments
            if segment.tool_call_id is not None
        }
        for segment in self.segments:
            if segment.tool_result_for is not None and segment.tool_result_for not in call_ids:
                raise ValueError("tool_result_for must reference a tool_call_id in the input")
        return self


class SourceSummaryDraftItem(Contract):
    category: SourceSummaryCategory
    text: str = Field(min_length=1)
    source_segment_ids: tuple[str, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_sources(self) -> SourceSummaryDraftItem:
        if len(set(self.source_segment_ids)) != len(self.source_segment_ids):
            raise ValueError("source_segment_ids must be unique")
        return self


class SourceSummaryDraft(Contract):
    summary_text: str = Field(min_length=1)
    summary_source_segment_ids: tuple[str, ...] = Field(min_length=1)
    items: tuple[SourceSummaryDraftItem, ...] = ()

    @model_validator(mode="after")
    def validate_summary_sources(self) -> SourceSummaryDraft:
        if len(set(self.summary_source_segment_ids)) != len(self.summary_source_segment_ids):
            raise ValueError("summary_source_segment_ids must be unique")
        return self


class SourceAttribution(Contract):
    segment_id: str = Field(min_length=1, max_length=200)
    source_ref: SourceRef
    speaker_role: SourceSpeakerRole
    source_position: int = Field(ge=1)
    timestamp: str | None = None
    tool_call_id: str | None = Field(default=None, max_length=200)
    tool_result_for: str | None = Field(default=None, max_length=200)


class SourceSummaryItem(Contract):
    item_id: str = Field(min_length=1, max_length=200)
    category: SourceSummaryCategory
    text: str = Field(min_length=1)
    sources: tuple[SourceAttribution, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_sources(self) -> SourceSummaryItem:
        segment_ids = [source.segment_id for source in self.sources]
        if len(set(segment_ids)) != len(segment_ids):
            raise ValueError("source summary items must not repeat the same segment attribution")
        return self


class SourceSummaryMetadata(Contract):
    summary_id: str
    model: str
    input_sha256: str
    output_sha256: str
    source_kind: Literal["selected_conversation", "plain_text"]
    source_container_ref: SourceRef | None = None
    source_segment_ids: tuple[str, ...]
    created_at: str


class SourceSummary(Contract):
    objective: str = Field(min_length=1)
    summary_text: str = Field(min_length=1)
    summary_sources: tuple[SourceAttribution, ...] = Field(min_length=1)
    items: tuple[SourceSummaryItem, ...] = ()
    exact_identifiers: dict[str, str] = Field(default_factory=dict)
    metadata: SourceSummaryMetadata

    def items_by_category(self, category: SourceSummaryCategory) -> tuple[SourceSummaryItem, ...]:
        return tuple(item for item in self.items if item.category == category)

    @model_validator(mode="after")
    def validate_sources(self) -> SourceSummary:
        allowed = set(self.metadata.source_segment_ids)
        seen_ids: set[str] = set()
        summary_segment_ids = [source.segment_id for source in self.summary_sources]
        if len(set(summary_segment_ids)) != len(summary_segment_ids):
            raise ValueError(
                "source summary narrative must not repeat the same segment attribution",
            )
        if any(source.segment_id not in allowed for source in self.summary_sources):
            raise ValueError(
                "source summary narrative contains a source reference outside its input",
            )
        for item in self.items:
            if item.item_id in seen_ids:
                raise ValueError("source summary item ids must be unique")
            seen_ids.add(item.item_id)
            if any(source.segment_id not in allowed for source in item.sources):
                raise ValueError("source summary contains a source reference outside its input")
        return self

