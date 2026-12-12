"""Async guided and hierarchical summarization with deterministic validation."""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel

from agents._support import invoke

from .contracts import (
    SessionEvent,
    SessionSummary,
    SourceAttribution,
    SourceSegment,
    SourceSummary,
    SourceSummaryDraft,
    SourceSummaryInput,
    SourceSummaryItem,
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
    return SummaryDraft.model_json_schema()


def source_draft_schema() -> dict[str, Any]:
    return SourceSummaryDraft.model_json_schema()


@dataclass(frozen=True)
class StructuredGenerationRequest:
    operation: str
    response_model_name: str
    response_schema: dict[str, Any]
    messages: tuple[dict[str, str], ...]

    def __iter__(self):
        return iter(self.messages)

    def __getitem__(self, index: int) -> dict[str, str]:
        return self.messages[index]

    def __len__(self) -> int:
        return len(self.messages)


SummarizeFunction = Callable[[StructuredGenerationRequest], Any | Awaitable[Any]]


def _canonical(value: Any) -> str:
    def normalize(current: Any) -> Any:
        if isinstance(current, BaseModel):
            return normalize(current.model_dump(mode="python"))
        if isinstance(current, tuple):
            return [normalize(item) for item in current]
        if isinstance(current, list):
            return [normalize(item) for item in current]
        if isinstance(current, dict):
            return {
                key: normalize(current[key])
                for key in sorted(current)
            }
        return current

    return json.dumps(
        normalize(value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _event_summary_input_hash_payload(request: SummaryInput) -> dict[str, Any]:
    """Return the validated payload hashed into event-summary ``input_sha256``.

    The digest is computed as ``_digest(_canonical(payload))``. The
    ``previous_summary`` field is excluded so the hash tracks only the
    authoritative input range, identifiers, and summarization limits.
    """

    return request.model_dump(exclude={"previous_summary": True})


def _source_summary_input_hash_payload(request: SourceSummaryInput) -> dict[str, Any]:
    """Return the validated payload hashed into source-summary ``input_sha256``.

    The digest is computed as ``_digest(_canonical(payload))`` over the full
    validated request, including ``objective``, ``source_kind``,
    ``source_container_ref``, ``required_identifiers``, and ``segments`` in
    their original application-supplied order.
    """

    return request.model_dump()


def _output_hash_payload(
    payload: dict[str, Any],
    metadata: SummaryMetadata | SourceSummaryMetadata,
) -> dict[str, Any]:
    """Return the full output payload hashed into ``output_sha256``.

    The digest is computed as ``_digest(_canonical(preimage))`` where
    ``preimage`` contains the complete application-enriched output plus all
    metadata fields. Application-generated identifiers, timestamps, source
    attributions, and metadata participate. ``metadata.output_sha256`` is set
    to an empty string before hashing so the digest is reproducible.
    """

    metadata_at_hash_time = metadata.model_dump()
    metadata_at_hash_time["output_sha256"] = ""
    return {**payload, "metadata": metadata_at_hash_time}


class SessionSummarizer:
    """Summarize only a completed event range using an injected model callable."""

    DEFAULT_MAX_SOURCE_SEGMENTS = 64
    DEFAULT_MAX_SOURCE_SEGMENT_CHARS = 8_000
    DEFAULT_MAX_SOURCE_TOTAL_CHARS = 40_000

    def __init__(self, summarize_fn: SummarizeFunction, *, model: str = "injected",
                 max_concurrency: int = 3, timeout: float = 60.0,
                 max_source_segments: int = DEFAULT_MAX_SOURCE_SEGMENTS,
                 max_source_segment_chars: int = DEFAULT_MAX_SOURCE_SEGMENT_CHARS,
                 max_source_total_chars: int = DEFAULT_MAX_SOURCE_TOTAL_CHARS) -> None:
        self.summarize_fn = summarize_fn
        self.model = model
        self.max_concurrency = max_concurrency
        self.timeout = timeout
        self.max_source_segments = max_source_segments
        self.max_source_segment_chars = max_source_segment_chars
        self.max_source_total_chars = max_source_total_chars
        if max_concurrency < 1 or timeout <= 0:
            raise ValueError("max_concurrency and timeout must be positive")
        if max_source_segments < 1 or max_source_segment_chars < 1 or max_source_total_chars < 1:
            raise ValueError("source-summary limits must be positive")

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
        generation_request = StructuredGenerationRequest(
            operation="event_summary",
            response_model_name="SummaryDraft",
            response_schema=draft_schema(),
            messages=tuple(prompt),
        )
        try:
            result = await invoke(self.summarize_fn, generation_request, timeout=self.timeout)
            if isinstance(result, str):
                result = json.loads(result)
            draft = SummaryDraft.model_validate(result)
        except Exception as exc:
            raise SummarizationError(f"summary generation failed: {type(exc).__name__}") from exc
        allowed = {event.event_id for event in events}
        for item in draft.covered_items():
            if not set(item.source_event_ids).issubset(allowed):
                raise SummarizationError("summary cited an event outside its input chunk")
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
            payload["exact_identifiers"] = dict(request.required_identifiers)
            coverage = "partial" if is_partial else "complete"
            metadata = SummaryMetadata(
                summary_id=f"summary_{uuid.uuid4().hex}",
                run_id=request.run_id,
                model=self.model,
                input_sha256=_digest(_canonical(_event_summary_input_hash_payload(request))),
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
            metadata.output_sha256 = _digest(_canonical(_output_hash_payload(payload, metadata)))
            payload["metadata"] = metadata
            summary = SessionSummary.model_validate(payload)
            return SummaryResult(summary=summary, kept_events=kept)
        except SummarizationError:
            raise
        except Exception as exc:
            raise SummarizationError(f"summary validation failed: {type(exc).__name__}") from exc

    async def summarize_sources(self, request: SourceSummaryInput) -> SourceSummary:
        serialized_segments = self._validate_source_input(request)
        prompt = source_prompt(
            objective=request.objective,
            source_kind=request.source_kind,
            identifiers=request.required_identifiers,
            serialized_segments=serialized_segments,
        )
        generation_request = StructuredGenerationRequest(
            operation="source_summary",
            response_model_name="SourceSummaryDraft",
            response_schema=source_draft_schema(),
            messages=tuple(prompt),
        )
        try:
            result = await invoke(self.summarize_fn, generation_request, timeout=self.timeout)
            if isinstance(result, str):
                result = json.loads(result)
            draft = SourceSummaryDraft.model_validate(result)
        except Exception as exc:
            raise SummarizationError(
                f"source summary generation failed: {type(exc).__name__}",
            ) from exc

        allowed = {segment.segment_id: segment for segment in request.segments}
        summary_sources = self._enrich_summary_sources(allowed, draft.summary_source_segment_ids)
        items = self._enrich_source_items(request, draft, allowed)
        payload = {
            "objective": request.objective,
            "summary_text": draft.summary_text,
            "summary_sources": summary_sources,
            "items": items,
            "exact_identifiers": dict(request.required_identifiers),
        }
        metadata = SourceSummaryMetadata(
            summary_id=f"summary_{uuid.uuid4().hex}",
            model=self.model,
            input_sha256=_digest(_canonical(_source_summary_input_hash_payload(request))),
            output_sha256="",
            source_kind=request.source_kind,
            source_container_ref=request.source_container_ref,
            source_segment_ids=tuple(segment.segment_id for segment in request.segments),
            created_at=datetime.now(UTC).isoformat(),
        )
        metadata.output_sha256 = _digest(_canonical(_output_hash_payload(payload, metadata)))
        payload["metadata"] = metadata
        try:
            return SourceSummary.model_validate(payload)
        except Exception as exc:
            raise SummarizationError(
                f"source summary validation failed: {type(exc).__name__}",
            ) from exc

    def _validate_source_input(self, request: SourceSummaryInput) -> str:
        segment_count = len(request.segments)
        if segment_count > self.max_source_segments:
            raise SummarizationError(
                "source summary input exceeds the configured segment-count limit: "
                f"{segment_count} > {self.max_source_segments}",
            )
        for segment in request.segments:
            size = len(segment.content)
            if size > self.max_source_segment_chars:
                raise SummarizationError(
                    "source summary input exceeds the configured per-segment content limit: "
                    f"{segment.segment_id} has {size} chars > {self.max_source_segment_chars}",
                )
        serialized_segments = _canonical([segment.model_dump() for segment in request.segments])
        total_chars = len(_canonical({
            "objective": request.objective,
            "required_identifiers": request.required_identifiers,
            "source_kind": request.source_kind,
            "source_container_ref": (
                request.source_container_ref.model_dump() if request.source_container_ref else None
            ),
            "segments": [segment.model_dump() for segment in request.segments],
        }))
        if total_chars > self.max_source_total_chars:
            raise SummarizationError(
                "source summary input exceeds the configured total serialized-input limit: "
                f"{total_chars} > {self.max_source_total_chars}",
            )
        return serialized_segments

    @staticmethod
    def _ordered_segments(
        allowed: dict[str, SourceSegment],
        segment_ids: tuple[str, ...],
        *,
        context: str,
    ) -> tuple[SourceSegment, ...]:
        missing = [segment_id for segment_id in segment_ids if segment_id not in allowed]
        if missing:
            raise SummarizationError(
                f"{context} cited a segment outside the supplied input: "
                + ", ".join(missing),
            )
        return tuple(sorted(
            (allowed[segment_id] for segment_id in segment_ids),
            key=lambda segment: segment.position,
        ))

    @staticmethod
    def _source_attributions(segments: tuple[SourceSegment, ...]) -> tuple[SourceAttribution, ...]:
        return tuple(
            SourceAttribution(
                segment_id=segment.segment_id,
                source_ref=segment.source_ref,
                speaker_role=segment.speaker_role,
                source_position=segment.position,
                timestamp=segment.timestamp,
                tool_call_id=segment.tool_call_id,
                tool_result_for=segment.tool_result_for,
            )
            for segment in segments
        )

    def _enrich_summary_sources(
        self,
        allowed: dict[str, SourceSegment],
        segment_ids: tuple[str, ...],
    ) -> tuple[SourceAttribution, ...]:
        segments = self._ordered_segments(
            allowed,
            segment_ids,
            context="source summary narrative",
        )
        return self._source_attributions(segments)

    def _enrich_source_items(
        self,
        request: SourceSummaryInput,
        draft: SourceSummaryDraft,
        allowed: dict[str, SourceSegment],
    ) -> tuple[SourceSummaryItem, ...]:
        items: list[SourceSummaryItem] = []
        for index, item in enumerate(draft.items, start=1):
            segments = self._ordered_segments(
                allowed,
                item.source_segment_ids,
                context="source summary item",
            )
            if (
                request.source_kind == "selected_conversation"
                and item.category == "decision"
                and any(segment.speaker_role != "user" for segment in segments)
            ):
                raise SummarizationError(
                    "source summary promoted non-user content to a user decision",
                )
            sources = self._source_attributions(segments)
            items.append(
                SourceSummaryItem(
                    item_id=f"item_{index}",
                    category=item.category,
                    text=item.text,
                    sources=sources,
                ),
            )
        return tuple(items)
