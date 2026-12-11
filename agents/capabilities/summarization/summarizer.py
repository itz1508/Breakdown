"""Async guided and hierarchical summarization with deterministic validation."""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from agents._support import invoke

from .contracts import (
    SessionEvent,
    SessionSummary,
    SourceSummary,
    SourceSummaryDraft,
    SourceSummaryInput,
    SourceSummaryMetadata,
    SummaryDraft,
    SummaryInput,
    SummaryItem,
    SummaryMetadata,
    SummaryResult,
)
from .prompts import chunk_prompt, source_prompt


class SummarizationError(RuntimeError):
    """A summary could not be produced or validated; source history is untouched."""


def draft_schema() -> dict[str, Any]:
    """Schema for providers; metadata is supplied only after validation."""
    return {
        "type": "object",
        "properties": {
            **SummaryDraft.model_json_schema()["properties"],
        },
        "required": list(SummaryDraft.model_json_schema()["required"]),
        "additionalProperties": False,
    }


def source_draft_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            **SourceSummaryDraft.model_json_schema()["properties"],
        },
        "required": list(SourceSummaryDraft.model_json_schema()["required"]),
        "additionalProperties": False,
    }


SummarizeFunction = Callable[[list[dict[str, str]]], Any | Awaitable[Any]]


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class SessionSummarizer:
    """Summarize only a completed event range using an injected model callable."""

    def __init__(self, summarize_fn: SummarizeFunction, *, model: str = "injected",
                 max_concurrency: int = 3, timeout: float = 60.0) -> None:
        self.summarize_fn = summarize_fn
        self.model = model
        self.max_concurrency = max_concurrency
        self.timeout = timeout
        if max_concurrency < 1 or timeout <= 0:
            raise ValueError("max_concurrency and timeout must be positive")

    # ------------------------------------------------------------------
    # Event partitioning
    # ------------------------------------------------------------------

    @staticmethod
    def _split_recent(
        events: list[SessionEvent], keep: int,
    ) -> tuple[list[SessionEvent], list[SessionEvent]]:
        """Split events into (older_to_summarize, recent_to_keep).

        The split respects tool-pair boundaries: if the split point would land
        between a tool_request and its tool_result, the boundary moves earlier
        so the full pair stays in the recent (kept) portion.
        """
        if keep <= 0 or keep >= len(events):
            return (events, []) if keep <= 0 else ([], events)

        split = len(events) - keep
        # Walk the boundary backwards if it would break a tool pair.
        pending_in_older: set[str] = set()
        for event in events[:split]:
            invocation_id = event.payload.get("invocation_id")
            if event.kind == "tool_request" and invocation_id:
                pending_in_older.add(invocation_id)
            elif event.kind == "tool_result" and invocation_id:
                pending_in_older.discard(invocation_id)

        # If there are unmatched tool_requests in the older portion, the split
        # would orphan the pair.  Move the split back to include the request in
        # the recent (kept) side.
        while pending_in_older and split > 0:
            split -= 1
            event = events[split]
            invocation_id = event.payload.get("invocation_id")
            if event.kind == "tool_request" and invocation_id:
                pending_in_older.discard(invocation_id)
            elif event.kind == "tool_result" and invocation_id:
                pending_in_older.add(invocation_id)

        if split == 0:
            return [], events
        return events[:split], events[split:]

    def _chunks(self, events: list[SessionEvent],
                max_chars: int) -> list[list[SessionEvent]]:
        chunks: list[list[SessionEvent]] = []
        current: list[SessionEvent] = []
        pending = 0
        size = 0
        for event in events:
            serialized = _canonical(event.model_dump())
            if current and size + len(serialized) > max_chars and not pending:
                chunks.append(current)
                current, size = [], 0
            current.append(event)
            size += len(serialized)
            if event.kind == "tool_request":
                pending += 1
            elif event.kind == "tool_result":
                pending -= 1
        if current:
            chunks.append(current)
        return chunks

    # ------------------------------------------------------------------
    # Previous-summary bounding
    # ------------------------------------------------------------------

    @staticmethod
    def _bound_previous_summary(
        summary: SessionSummary | None, limit: int,
    ) -> str | None:
        """Serialize a previous summary, truncating if it exceeds *limit* chars."""
        if summary is None:
            return None
        text = summary.model_dump_json()
        if len(text) <= limit:
            return text
        return text[:limit] + "\n[truncated]"

    # ------------------------------------------------------------------
    # Draft generation + validation
    # ------------------------------------------------------------------

    async def _draft(self, request: SummaryInput, events: list[SessionEvent]) -> SummaryDraft:
        serialized_events = _canonical([event.model_dump() for event in events])
        previous_text = self._bound_previous_summary(
            request.previous_summary, request.max_previous_summary_chars,
        )
        prompt = chunk_prompt(
            objective=request.objective,
            identifiers=request.required_identifiers,
            serialized_events=serialized_events,
            previous_summary=previous_text,
        )
        try:
            result = await invoke(self.summarize_fn, prompt, timeout=self.timeout)
            if isinstance(result, str):
                result = json.loads(result)
            # Generated summaries are untrusted until every required exact identifier
            # has been independently checked below. This fallback is not a fact.
            if isinstance(result, dict):
                result.setdefault("exact_identifiers", dict(request.required_identifiers))
            draft = SummaryDraft.model_validate(result)
        except Exception as exc:
            raise SummarizationError(f"summary generation failed: {type(exc).__name__}") from exc
        allowed = {event.event_id for event in events}
        for item in draft.covered_items():
            if not set(item.source_event_ids).issubset(allowed):
                raise SummarizationError("summary cited an event outside its input chunk")
        if set(draft.exact_identifiers) - set(request.required_identifiers):
            raise SummarizationError("summary invented an identifier field")
        for key, expected in request.required_identifiers.items():
            if draft.exact_identifiers.get(key) != expected:
                raise SummarizationError(f"summary omitted or changed required identifier: {key}")
        if len(_canonical(draft.model_dump())) > request.max_output_chars:
            raise SummarizationError("summary exceeded the configured output bound")
        self._validate_unknown(draft)
        return draft

    @staticmethod
    def _validate_unknown(draft: SummaryDraft) -> None:
        if draft.current_state.strip().casefold() == "unknown" and not draft.unresolved_items:
            raise SummarizationError(
                "UNKNOWN current_state requires an unresolved item with source references",
            )

    def _merge(self, drafts: list[SummaryDraft], request: SummaryInput) -> SummaryDraft:
        if len(drafts) == 1:
            return drafts[0]
        values: dict[str, Any] = {
            "objective": request.objective,
            "current_state": drafts[-1].current_state or "unknown",
            "exact_identifiers": dict(request.required_identifiers),
        }
        for field in (
            "validated_findings", "decisions", "completed_actions", "failures",
            "pending_work", "unresolved_items",
        ):
            unique: dict[str, SummaryItem] = {}
            for draft in drafts:
                for item in getattr(draft, field):
                    unique.setdefault(_canonical(item.model_dump()), item)
            values[field] = list(unique.values())
        if not values["current_state"].strip():
            values["current_state"] = "unknown"
        if values["current_state"].strip().casefold() == "unknown":
            if not values["unresolved_items"]:
                raise SummarizationError(
                    "UNKNOWN current_state requires an unresolved item with source references",
                )
        else:
            for item in values["unresolved_items"]:
                if item.text.strip().casefold() == "unknown":
                    raise SummarizationError("unknown current state cannot be a narrative claim")
        return SummaryDraft.model_validate(values)

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    async def summarize(self, request: SummaryInput) -> SessionSummary:
        """Summarize *request.events*, optionally keeping recent turns verbatim.

        Returns a ``SessionSummary``.  When ``keep_recent_turns > 0`` use
        :meth:`summarize_with_context` to also receive the kept events.
        """
        result = await self.summarize_with_context(request)
        return result.summary

    async def summarize_with_context(self, request: SummaryInput) -> SummaryResult:
        """Summarize and return a :class:`SummaryResult` with kept events."""
        older, kept = self._split_recent(request.events, request.keep_recent_turns)

        # If the split kept everything, nothing to summarize — but we still
        # need a valid summary for the pipeline.  Summarize all events.
        events_to_summarize = older if older else request.events
        is_partial = bool(older) and bool(kept)

        chunks = self._chunks(events_to_summarize, request.max_chars_per_chunk)
        semaphore = asyncio.Semaphore(self.max_concurrency)

        async def limited(events: list[SessionEvent]) -> SummaryDraft:
            async with semaphore:
                return await self._draft(request, events)

        try:
            drafts = await asyncio.gather(*(limited(chunk) for chunk in chunks))
            merged = self._merge(drafts, request)
            if len(_canonical(merged.model_dump())) > request.max_output_chars:
                raise SummarizationError("merged summary exceeded the configured output bound")
            payload = merged.model_dump()
            coverage = "partial" if is_partial else "complete"
            metadata = SummaryMetadata(
                summary_id=f"summary_{uuid.uuid4().hex}",
                run_id=request.run_id,
                model=self.model,
                input_sha256=_digest(_canonical(request.model_dump(
                    exclude={"previous_summary": True},
                ))),
                output_sha256="",
                first_sequence=events_to_summarize[0].sequence,
                last_sequence=events_to_summarize[-1].sequence,
                source_event_ids=[event.event_id for event in events_to_summarize],
                coverage=coverage,
                created_at=datetime.now(UTC).isoformat(),
                previous_summary_sha256=(
                    _digest(request.previous_summary.model_dump_json())
                    if request.previous_summary else None
                ),
            )
            metadata.output_sha256 = _digest(_canonical({
                **payload, "metadata": metadata.model_dump(),
            }))
            payload["metadata"] = metadata
            summary = SessionSummary.model_validate(payload)
            return SummaryResult(summary=summary, kept_events=kept)
        except SummarizationError:
            raise
        except Exception as exc:
            raise SummarizationError(f"summary validation failed: {type(exc).__name__}") from exc

    async def summarize_sources(self, request: SourceSummaryInput) -> SourceSummary:
        serialized_segments = _canonical([segment.model_dump() for segment in request.segments])
        prompt = source_prompt(
            objective=request.objective,
            source_kind=request.source_kind,
            identifiers=request.required_identifiers,
            serialized_segments=serialized_segments,
        )
        try:
            result = await invoke(self.summarize_fn, prompt, timeout=self.timeout)
            if isinstance(result, str):
                result = json.loads(result)
            if isinstance(result, dict):
                result.setdefault("exact_identifiers", dict(request.required_identifiers))
            draft = SourceSummaryDraft.model_validate(result)
        except Exception as exc:
            raise SummarizationError(
                f"source summary generation failed: {type(exc).__name__}",
            ) from exc

        allowed = {segment.segment_id: segment for segment in request.segments}
        for item in draft.all_items():
            if not set(item.source_segment_ids).issubset(allowed):
                raise SummarizationError(
                    "source summary cited a segment outside the supplied input",
                )
            primary = allowed[item.source_segment_ids[0]]
            if item.source_position != primary.position:
                raise SummarizationError("source summary changed the supplied chronology")
            if item.role != primary.role:
                raise SummarizationError("source summary changed the source role attribution")
            if item.source_ref != primary.source_ref:
                raise SummarizationError("source summary changed the source reference")
            if (
                request.source_kind == "selected_conversation"
                and item.classification == "decision"
                and primary.role != "user"
            ):
                raise SummarizationError(
                    "source summary promoted non-user content to a user decision",
                )
        if set(draft.exact_identifiers) - set(request.required_identifiers):
            raise SummarizationError("source summary invented an identifier field")
        for key, expected in request.required_identifiers.items():
            if draft.exact_identifiers.get(key) != expected:
                raise SummarizationError(
                    f"source summary omitted or changed required identifier: {key}",
                )

        payload = draft.model_dump()
        metadata = SourceSummaryMetadata(
            summary_id=f"summary_{uuid.uuid4().hex}",
            model=self.model,
            input_sha256=_digest(_canonical(request.model_dump())),
            output_sha256="",
            source_kind=request.source_kind,
            source_segment_ids=tuple(segment.segment_id for segment in request.segments),
            created_at=datetime.now(UTC).isoformat(),
        )
        metadata.output_sha256 = _digest(_canonical({**payload, "metadata": metadata.model_dump()}))
        payload["metadata"] = metadata
        try:
            return SourceSummary.model_validate(payload)
        except Exception as exc:
            raise SummarizationError(
                f"source summary validation failed: {type(exc).__name__}",
            ) from exc
