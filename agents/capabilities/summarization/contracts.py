"""Contracts for summarizing public workflow events, not private reasoning."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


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
    exact_identifiers: dict[str, str] = Field(default_factory=dict)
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

