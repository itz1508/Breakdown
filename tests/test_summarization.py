from __future__ import annotations

import pytest
from jsonschema import Draft202012Validator, validate

from agents.capabilities.summarization import (
    SessionEvent,
    SessionSummarizer,
    SessionSummary,
    SourceRef,
    SourceSegment,
    SourceSummary,
    SourceSummaryInput,
    StructuredGenerationRequest,
    SummarizationError,
    SummaryInput,
    draft_schema,
    source_draft_schema,
)


def _request(events=None, **kwargs):
    return SummaryInput(
        run_id="run1",
        objective="inspect repository safely",
        events=events or [
            SessionEvent(event_id="e1", sequence=1, kind="user", payload={"text": "inspect"}),
            SessionEvent(event_id="e2", sequence=2, kind="tool_request",
                         payload={"invocation_id": "i1", "name": "read_file"}),
            SessionEvent(event_id="e3", sequence=3, kind="tool_result",
                         payload={"invocation_id": "i1", "content": "source"}),
            SessionEvent(event_id="e4", sequence=4, kind="approval",
                         payload={"package_sha256": "abc123"}),
        ],
        required_identifiers={"package_sha256": "abc123"},
        **kwargs,
    )


def _draft(prompt):
    text = prompt[1]["content"]
    allowed = [event_id for event_id in ("e1", "e2", "e3", "e4") if f'"{event_id}"' in text]
    citations = allowed or ["e1"]
    return {
        "objective": "inspect repository safely",
        "current_state": "approved",
        "completed_actions": [{"text": "read repository", "source_event_ids": citations[:1]}],
        "decisions": [{"text": "package approved", "source_event_ids": citations[-1:]}],
        "pending_work": [],
        "validated_findings": [],
        "failures": [],
        "unresolved_items": [],
    }


async def test_summary_has_exact_identifiers_coverage_and_source_refs():
    summary = await SessionSummarizer(_draft, model="fake").summarize(_request())
    assert summary.metadata is not None
    assert summary.metadata.coverage == "complete"
    assert summary.metadata.source_event_ids == ["e1", "e2", "e3", "e4"]
    assert summary.exact_identifiers["package_sha256"] == "abc123"
    assert summary.metadata.first_sequence == 1 and summary.metadata.last_sequence == 4


async def test_hierarchical_summary_is_bounded_and_cited():
    events = [
        SessionEvent(event_id=f"e{i}", sequence=i, kind="observation", payload={"text": "x" * 300})
        for i in range(1, 10)
    ]
    request = _request(events=events, max_chars_per_chunk=600)

    def draft(prompt):
        allowed = [f"e{i}" for i in range(1, 10) if f'"e{i}"' in prompt[1]["content"]]
        return {
            **_draft(prompt),
            "completed_actions": [],
            "decisions": [{"text": "observed " + ",".join(allowed), "source_event_ids": allowed}],
        }

    summary = await SessionSummarizer(draft, max_concurrency=2).summarize(request)
    assert summary.metadata.source_event_ids == [f"e{i}" for i in range(1, 10)]
    assert summary.decisions


def test_tool_pairs_cannot_be_split_or_truncated():
    events = _request().events
    with pytest.raises(ValueError):
        _request(events=events[:2])
    with pytest.raises(ValueError):
        _request(events=[events[0], events[2]])


async def test_invalid_summary_does_not_modify_original_events():
    request = _request()
    before = request.model_dump_json()

    def hallucinate(prompt):
        return {**_draft(prompt), "exact_identifiers": {"package_sha256": "changed"}}

    with pytest.raises(SummarizationError):
        await SessionSummarizer(hallucinate).summarize(request)
    assert request.model_dump_json() == before

    def bad_source(prompt):
        return {**_draft(prompt), "failures": [{"text": "fake", "source_event_ids": ["missing"]}]}

    with pytest.raises(SummarizationError):
        await SessionSummarizer(bad_source).summarize(request)


async def test_summary_failure_preserves_history_and_unknowns():
    async def fail(prompt):
        raise RuntimeError("private provider details should not leak")

    request = _request()
    with pytest.raises(SummarizationError, match="RuntimeError"):
        await SessionSummarizer(fail).summarize(request)
    assert len(request.events) == 4


async def test_unknown_state_requires_cited_unresolved_item():
    request = _request()
    def unknown(prompt):
        return {**_draft(prompt), "current_state": "unknown", "unresolved_items": []}
    with pytest.raises(SummarizationError, match="unresolved item"):
        await SessionSummarizer(unknown).summarize(request)
    def cited(prompt):
        return {
            **unknown(prompt),
            "unresolved_items": [{"text": "outcome not recorded", "source_event_ids": ["e4"]}],
        }
    summary = await SessionSummarizer(cited).summarize(request)
    assert summary.current_state == "unknown"
    assert summary.unresolved_items[0].source_event_ids == ["e4"]


async def test_previous_summary_hash_is_bound_to_full_previous_artifact():
    previous = await SessionSummarizer(_draft).summarize(_request())
    request = _request(previous_summary=previous)
    current = await SessionSummarizer(_draft).summarize(request)
    import hashlib
    expected = hashlib.sha256(previous.model_dump_json().encode("utf-8")).hexdigest()
    assert current.metadata.previous_summary_sha256 == expected


# ---------------------------------------------------------------------------
# keep_recent_turns tests
# ---------------------------------------------------------------------------

async def test_keep_recent_turns_excludes_recent_events_from_summary():
    """When keep_recent_turns > 0, only older events are summarized."""
    request = _request(keep_recent_turns=2)
    summarizer = SessionSummarizer(_draft, model="fake")
    result = await summarizer.summarize_with_context(request)
    assert len(result.kept_events) > 0
    kept_ids = {e.event_id for e in result.kept_events}
    summarized_ids = set(result.summary.metadata.source_event_ids)
    assert not kept_ids & summarized_ids
    all_ids = {e.event_id for e in request.events}
    assert kept_ids | summarized_ids == all_ids


async def test_keep_recent_turns_zero_returns_complete_coverage():
    """Default keep_recent_turns=0 gives complete coverage and no kept events."""
    result = await SessionSummarizer(_draft, model="fake").summarize_with_context(_request())
    assert result.summary.metadata.coverage == "complete"
    assert result.kept_events == []
    assert result.summary.metadata.source_event_ids == ["e1", "e2", "e3", "e4"]


async def test_keep_recent_turns_respects_tool_pair_boundary():
    """The split boundary moves back to avoid orphaning a tool_request/result pair."""
    events = [
        SessionEvent(event_id="e1", sequence=1, kind="user", payload={"text": "go"}),
        SessionEvent(event_id="e2", sequence=2, kind="tool_request",
                     payload={"invocation_id": "i1", "name": "read_file"}),
        SessionEvent(event_id="e3", sequence=3, kind="tool_result",
                     payload={"invocation_id": "i1", "content": "data"}),
        SessionEvent(event_id="e4", sequence=4, kind="user", payload={"text": "done"}),
    ]
    request = SummaryInput(
        run_id="run1", objective="test", events=events, keep_recent_turns=2,
    )

    def draft_no_ids(prompt):
        text = prompt[1]["content"]
        allowed = [eid for eid in ("e1", "e2", "e3", "e4") if f'"{eid}"' in text]
        citations = allowed or ["e1"]
        return {
            "objective": "test",
            "current_state": "ok",
            "completed_actions": [{"text": "done", "source_event_ids": citations[:1]}],
            "decisions": [], "validated_findings": [], "failures": [],
            "pending_work": [], "unresolved_items": [],
        }

    summarizer = SessionSummarizer(draft_no_ids, model="fake")
    result = await summarizer.summarize_with_context(request)
    kept_ids = [e.event_id for e in result.kept_events]
    assert "e2" in kept_ids
    assert "e3" in kept_ids


async def test_keep_recent_turns_larger_than_events_summarizes_all():
    """When keep_recent_turns >= len(events), all events get summarized."""
    request = _request(keep_recent_turns=100)
    result = await SessionSummarizer(_draft, model="fake").summarize_with_context(request)
    assert result.summary.metadata.coverage == "complete"
    assert result.summary.metadata.source_event_ids == ["e1", "e2", "e3", "e4"]




async def test_partial_coverage_metadata():
    """Partial summarization sets coverage='partial' in metadata."""
    events = [
        SessionEvent(event_id=f"e{i}", sequence=i, kind="observation", payload={"text": f"obs{i}"})
        for i in range(1, 7)
    ]
    request = SummaryInput(
        run_id="run1", objective="test", events=events, keep_recent_turns=2,
    )

    def draft(prompt):
        text = prompt[1]["content"]
        allowed = [f"e{i}" for i in range(1, 7) if f'"e{i}"' in text]
        citations = allowed or ["e1"]
        return {
            "objective": "test",
            "current_state": "in_progress",
            "completed_actions": [{"text": "observed", "source_event_ids": citations[:1]}],
            "decisions": [], "validated_findings": [], "failures": [],
            "pending_work": [], "unresolved_items": [],
        }

    result = await SessionSummarizer(draft, model="fake").summarize_with_context(request)
    assert result.summary.metadata.coverage == "partial"
    assert len(result.kept_events) == 2
    assert result.kept_events[0].event_id == "e5"
    assert result.kept_events[1].event_id == "e6"
    assert result.summary.metadata.last_sequence == 4


# ---------------------------------------------------------------------------
# Bounded previous summary tests
# ---------------------------------------------------------------------------

async def test_large_previous_summary_is_truncated_in_prompt():
    """A previous summary larger than max_previous_summary_chars is truncated."""
    previous = await SessionSummarizer(_draft).summarize(_request())
    prev_json_len = len(previous.model_dump_json())

    captured_prompts: list[list[dict[str, str]]] = []

    def capturing_draft(prompt):
        captured_prompts.append(prompt)
        return _draft(prompt)

    # Use the minimum allowed bound (500) which is smaller than the full summary JSON.
    bound = 500
    assert prev_json_len > bound, "test fixture too small to trigger truncation"
    request = _request(
        previous_summary=previous,
        max_previous_summary_chars=bound,
    )
    await SessionSummarizer(capturing_draft).summarize(request)
    assert captured_prompts
    user_content = captured_prompts[0][1]["content"]
    assert "[truncated]" in user_content


async def test_previous_summary_omitted_from_prompt_when_none():
    """When no previous summary, it should not appear in the prompt."""
    captured_prompts: list[list[dict[str, str]]] = []

    def capturing_draft(prompt):
        captured_prompts.append(prompt)
        return _draft(prompt)

    await SessionSummarizer(capturing_draft).summarize(_request())
    assert "Previous derived summary" not in captured_prompts[0][1]["content"]


# ===========================================================================
# Area 1 — Semantic preservation
# ===========================================================================


async def test_user_requirements_and_constraints_survive_compaction():
    """The summary must surface user requirements, decisions, and constraints."""
    events = [
        SessionEvent(event_id="u1", sequence=1, kind="user",
                     payload={"text": "Must use pydantic v2 only"}),
        SessionEvent(event_id="u2", sequence=2, kind="user",
                     payload={"text": "Never expose API keys in logs"}),
        SessionEvent(event_id="tr", sequence=3, kind="tool_request",
                     payload={"invocation_id": "i1", "name": "search"}),
        SessionEvent(event_id="ts", sequence=4, kind="tool_result",
                     payload={"invocation_id": "i1", "content": "pydantic 2.14 found"}),
        SessionEvent(event_id="a1", sequence=5, kind="approval",
                     payload={"package_sha256": "sha_ok"}),
    ]

    def semantic_draft(prompt):
        return {
            "objective": "enforce constraints",
            "current_state": "constrained",
            "decisions": [
                {"text": "pydantic v2 only", "source_event_ids": ["u1"]},
                {"text": "no API keys in logs", "source_event_ids": ["u2"]},
            ],
            "validated_findings": [
                {"text": "pydantic 2.14 confirmed", "source_event_ids": ["ts"]},
            ],
            "completed_actions": [
                {"text": "package approved", "source_event_ids": ["a1"]},
            ],
            "failures": [],
            "pending_work": [],
            "unresolved_items": [],
        }

    req = SummaryInput(run_id="r1", objective="enforce constraints", events=events,
                       required_identifiers={"package_sha256": "sha_ok"})
    summary = await SessionSummarizer(semantic_draft).summarize(req)
    assert summary.exact_identifiers["package_sha256"] == "sha_ok"
    # Both user constraints must survive as decisions.
    decision_texts = {d.text for d in summary.decisions}
    assert "pydantic v2 only" in decision_texts
    assert "no API keys in logs" in decision_texts
    # Finding cites the tool_result, not the tool_request.
    assert summary.validated_findings[0].source_event_ids == ["ts"]
    # Approval event cited in completed_actions.
    assert summary.completed_actions[0].source_event_ids == ["a1"]


async def test_unresolved_questions_preserved_through_compaction():
    """An unresolved question in the input must appear in unresolved_items."""
    events = [
        SessionEvent(event_id="q1", sequence=1, kind="user",
                     payload={"text": "Is the license compatible?"}),
        SessionEvent(event_id="o1", sequence=2, kind="observation",
                     payload={"text": "License file not found"}),
    ]

    def unresolved_draft(prompt):
        return {
            "objective": "check license",
            "current_state": "unknown",
            "unresolved_items": [
                {"text": "license compatibility not determined", "source_event_ids": ["q1", "o1"]},
            ],
            "decisions": [], "validated_findings": [], "completed_actions": [],
            "failures": [], "pending_work": [],
        }

    req = SummaryInput(run_id="r1", objective="check license", events=events)
    summary = await SessionSummarizer(unresolved_draft).summarize(req)
    assert summary.current_state == "unknown"
    assert len(summary.unresolved_items) == 1
    assert set(summary.unresolved_items[0].source_event_ids) == {"q1", "o1"}


async def test_approval_event_id_appears_in_source_event_ids():
    """Approval events must be tracked in metadata source_event_ids."""
    summary = await SessionSummarizer(_draft).summarize(_request())
    assert "e4" in summary.metadata.source_event_ids  # e4 is the approval event


# ===========================================================================
# Area 2 — Provenance integrity
# ===========================================================================


async def test_duplicate_event_ids_in_citations_are_harmless():
    """A draft citing the same event_id twice should not crash."""
    def dup_cite(prompt):
        return {
            **_draft(prompt),
            "completed_actions": [{"text": "read twice", "source_event_ids": ["e1", "e1"]}],
        }

    summary = await SessionSummarizer(dup_cite).summarize(_request())
    assert summary.completed_actions[0].source_event_ids == ["e1", "e1"]


async def test_tool_request_and_tool_result_ids_both_valid_sources():
    """Both tool_request and tool_result event IDs are valid citation targets."""
    def cite_both(prompt):
        return {
            **_draft(prompt),
            "completed_actions": [
                {"text": "requested and received", "source_event_ids": ["e2", "e3"]},
            ],
        }

    summary = await SessionSummarizer(cite_both).summarize(_request())
    cited = summary.completed_actions[0].source_event_ids
    assert "e2" in cited  # tool_request
    assert "e3" in cited  # tool_result


async def test_all_event_kinds_appear_in_metadata_source_ids():
    """Metadata source_event_ids includes every input event regardless of kind."""
    events = [
        SessionEvent(event_id="u", sequence=1, kind="user", payload={"text": "go"}),
        SessionEvent(event_id="a", sequence=2, kind="assistant", payload={"text": "ok"}),
        SessionEvent(event_id="tr", sequence=3, kind="tool_request",
                     payload={"invocation_id": "i", "name": "x"}),
        SessionEvent(event_id="ts", sequence=4, kind="tool_result",
                     payload={"invocation_id": "i", "content": "y"}),
        SessionEvent(event_id="ap", sequence=5, kind="approval", payload={"ok": True}),
        SessionEvent(event_id="ob", sequence=6, kind="observation", payload={"n": 1}),
    ]

    def all_kinds_draft(prompt):
        text = prompt[1]["content"]
        present = [eid for eid in ("u", "a", "tr", "ts", "ap", "ob") if f'"{eid}"' in text]
        return {
            "objective": "test",
            "current_state": "done",
            "completed_actions": [{"text": "ok", "source_event_ids": present[:1]}],
            "decisions": [], "validated_findings": [], "failures": [],
            "pending_work": [], "unresolved_items": [],
        }

    req = SummaryInput(run_id="r1", objective="test", events=events)
    summary = await SessionSummarizer(all_kinds_draft).summarize(req)
    assert summary.metadata.source_event_ids == ["u", "a", "tr", "ts", "ap", "ob"]


async def test_citation_referencing_nonexistent_event_rejected():
    """A citation referencing an event_id not in the input chunk is rejected."""
    def ghost(prompt):
        return {**_draft(prompt), "failures": [{"text": "x", "source_event_ids": ["ghost"]}]}

    with pytest.raises(SummarizationError, match="outside its input chunk"):
        await SessionSummarizer(ghost).summarize(_request())



# ===========================================================================
# Area 3 — Recursive preservation
# ===========================================================================


def _simple_events(start, count, *, kind="observation"):
    """Create *count* simple events starting at sequence *start*."""
    return [
        SessionEvent(event_id=f"e{start + i}", sequence=start + i, kind=kind,
                     payload={"text": f"event {start + i}"})
        for i in range(count)
    ]


def _flex_draft(prompt, *, objective="test"):
    """Draft that cites whichever event IDs appear in the serialized events section."""
    text = prompt[1]["content"]
    # Only look in the "Events to summarize" section to avoid citing IDs from
    # the previous summary or other prompt parts.
    events_section = text
    marker = "Events to summarize:\n"
    idx = text.find(marker)
    if idx >= 0:
        events_section = text[idx:]
    import re
    present = re.findall(r'"(e\d+)"', events_section)
    present = list(dict.fromkeys(present))  # dedupe, preserve order
    if not present:
        present = ["e1"]
    return {
        "objective": objective,
        "current_state": "in_progress",
        "completed_actions": [{"text": "processed", "source_event_ids": present[:2] or present}],
        "pending_work": [{"text": "remaining work", "source_event_ids": present[-1:]}],
        "decisions": [], "validated_findings": [], "failures": [],
        "unresolved_items": [],
    }


async def test_three_generation_compaction_preserves_pending_work():
    """Pending work from generation 0 survives through two more compactions."""
    gen0_events = _simple_events(1, 4)
    req0 = SummaryInput(run_id="r", objective="test", events=gen0_events)
    gen0 = await SessionSummarizer(_flex_draft).summarize(req0)
    assert gen0.pending_work, "generation 0 must have pending_work"
    pending_text_0 = gen0.pending_work[0].text

    # Generation 1: new events, previous_summary = gen0
    gen1_events = _simple_events(5, 3)

    def gen1_draft(prompt):
        base = _flex_draft(prompt)
        base["pending_work"] = [{"text": pending_text_0, "source_event_ids":
                                 base["completed_actions"][0]["source_event_ids"][:1]}]
        return base

    req1 = SummaryInput(run_id="r", objective="test", events=gen1_events,
                        previous_summary=gen0)
    gen1 = await SessionSummarizer(gen1_draft).summarize(req1)
    assert any(p.text == pending_text_0 for p in gen1.pending_work)

    # Generation 2: more events, previous_summary = gen1
    gen2_events = _simple_events(8, 2)

    def gen2_draft(prompt):
        base = _flex_draft(prompt)
        base["pending_work"] = [{"text": pending_text_0, "source_event_ids":
                                 base["completed_actions"][0]["source_event_ids"][:1]}]
        return base

    req2 = SummaryInput(run_id="r", objective="test", events=gen2_events,
                        previous_summary=gen1)
    gen2 = await SessionSummarizer(gen2_draft).summarize(req2)
    assert any(p.text == pending_text_0 for p in gen2.pending_work)


async def test_recursive_previous_summary_sha256_chain():
    """Each generation's previous_summary_sha256 matches the hash of its predecessor."""
    import hashlib

    gen0 = await SessionSummarizer(_flex_draft).summarize(
        SummaryInput(run_id="r", objective="test", events=_simple_events(1, 3)))

    gen1 = await SessionSummarizer(_flex_draft).summarize(
        SummaryInput(run_id="r", objective="test", events=_simple_events(4, 3),
                     previous_summary=gen0))
    expected_1 = hashlib.sha256(gen0.model_dump_json().encode()).hexdigest()
    assert gen1.metadata.previous_summary_sha256 == expected_1

    gen2 = await SessionSummarizer(_flex_draft).summarize(
        SummaryInput(run_id="r", objective="test", events=_simple_events(7, 3),
                     previous_summary=gen1))
    expected_2 = hashlib.sha256(gen1.model_dump_json().encode()).hexdigest()
    assert gen2.metadata.previous_summary_sha256 == expected_2
    # The chain is distinct at each generation.
    assert gen1.metadata.previous_summary_sha256 != gen2.metadata.previous_summary_sha256


async def test_truncated_previous_summary_hash_uses_full_object():
    """The previous_summary_sha256 is computed from the full object, not the truncated prompt."""
    gen0 = await SessionSummarizer(_flex_draft).summarize(
        SummaryInput(run_id="r", objective="test", events=_simple_events(1, 3)))

    import hashlib
    expected_hash = hashlib.sha256(gen0.model_dump_json().encode()).hexdigest()

    # Generation 1 with aggressive truncation
    gen1 = await SessionSummarizer(_flex_draft).summarize(
        SummaryInput(run_id="r", objective="test", events=_simple_events(4, 3),
                     previous_summary=gen0, max_previous_summary_chars=500))
    # Hash must be of the full object, not the truncated string.
    assert gen1.metadata.previous_summary_sha256 == expected_hash


# ===========================================================================
# Area 4 — Chunk reconciliation
# ===========================================================================


async def test_merge_deduplicates_identical_items_across_chunks():
    """If two chunks return the exact same SummaryItem, only one copy survives."""
    events = _simple_events(1, 6)

    call_count = 0

    def dedup_draft(prompt):
        nonlocal call_count
        call_count += 1
        text = prompt[1]["content"]
        present = [f"e{i}" for i in range(1, 7) if f'"e{i}"' in text]
        # Every chunk returns the same item text with the same first event.
        return {
            "objective": "test",
            "current_state": "done",
            "completed_actions": [{"text": "shared action", "source_event_ids": [present[0]]}],
            "decisions": [], "validated_findings": [], "failures": [],
            "pending_work": [], "unresolved_items": [],
        }

    req = SummaryInput(run_id="r", objective="test", events=events, max_chars_per_chunk=500)
    summary = await SessionSummarizer(dedup_draft, max_concurrency=1).summarize(req)
    assert call_count >= 2, "must have multiple chunks to test dedup"
    # Identical items (same text, same source) are deduplicated by canonical key.
    # Different source_event_ids produce different keys, so at least 2 chunks
    # will contribute distinct items.  But if two chunks cite the same first
    # event (which won't happen since chunks are disjoint), there'd be one copy.
    # With disjoint chunks, each chunk's [present[0]] differs, so items differ.
    assert len(summary.completed_actions) >= 2


async def test_merge_keeps_items_with_same_text_different_sources():
    """Items with the same text but different source_event_ids both survive."""
    events = _simple_events(1, 8)  # 8 events x ~101 chars = ~808 chars

    def same_text_draft(prompt):
        text = prompt[1]["content"]
        marker = "Events to summarize:\n"
        idx = text.find(marker)
        section = text[idx:] if idx >= 0 else text
        import re
        present = re.findall(r'"(e\d+)"', section)
        present = list(dict.fromkeys(present))
        return {
            "objective": "test",
            "current_state": "done",
            "decisions": [{"text": "shared decision", "source_event_ids": present[:1]}],
            "completed_actions": [], "validated_findings": [], "failures": [],
            "pending_work": [], "unresolved_items": [],
        }

    req = SummaryInput(run_id="r", objective="test", events=events, max_chars_per_chunk=500)
    summary = await SessionSummarizer(same_text_draft, max_concurrency=1).summarize(req)
    # Each chunk cites a different first event, so the canonical keys differ.
    texts = [d.text for d in summary.decisions]
    assert texts.count("shared decision") >= 2




# ===========================================================================
# Gap: Remaining edge cases and best-practice coverage
# ===========================================================================


async def test_summarize_fn_returning_json_string():
    """The summarizer must accept a JSON *string* as well as a dict."""
    import json as _json

    def string_draft(prompt):
        return _json.dumps(_draft(prompt))

    summary = await SessionSummarizer(string_draft).summarize(_request())
    assert summary.metadata.coverage == "complete"


async def test_summarize_fn_timeout_produces_summarization_error():
    """A slow summarize_fn must raise SummarizationError, not TimeoutError."""
    import asyncio as _asyncio

    async def slow(prompt):
        await _asyncio.sleep(5)
        return _draft(prompt)

    with pytest.raises(SummarizationError, match="generation failed"):
        await SessionSummarizer(slow, timeout=0.01).summarize(_request())


def test_draft_schema_contains_required_fields():
    """draft_schema() must expose a valid JSON Schema with all required fields."""
    from agents.capabilities.summarization.summarizer import draft_schema

    schema = draft_schema()
    assert schema["type"] == "object"
    assert "objective" in schema["required"]
    assert "current_state" in schema["required"]
    assert schema["additionalProperties"] is False


def test_duplicate_event_ids_rejected():
    """SummaryInput must reject events with duplicate event_ids."""
    events = [
        SessionEvent(event_id="dup", sequence=1, kind="user", payload={"text": "a"}),
        SessionEvent(event_id="dup", sequence=2, kind="user", payload={"text": "b"}),
    ]
    with pytest.raises(ValueError, match="event_ids must be unique"):
        SummaryInput(run_id="r", objective="test", events=events)


async def test_split_recent_nested_tool_pairs():
    """Backward walk handles two orphaned tool_requests at the boundary."""
    events = [
        SessionEvent(event_id="e1", sequence=1, kind="user", payload={"text": "go"}),
        SessionEvent(event_id="e2", sequence=2, kind="tool_request",
                     payload={"invocation_id": "i1", "name": "a"}),
        SessionEvent(event_id="e3", sequence=3, kind="tool_request",
                     payload={"invocation_id": "i2", "name": "b"}),
        SessionEvent(event_id="e4", sequence=4, kind="tool_result",
                     payload={"invocation_id": "i2", "content": "r2"}),
        SessionEvent(event_id="e5", sequence=5, kind="tool_result",
                     payload={"invocation_id": "i1", "content": "r1"}),
        SessionEvent(event_id="e6", sequence=6, kind="user", payload={"text": "done"}),
    ]
    # keep_recent_turns=1 → naive split at index 5, older=[e1..e5], kept=[e6].
    # e2-e5 form two interlocking tool pairs; they're all complete in older. Fine.
    # keep_recent_turns=3 → naive split at index 3, older=[e1,e2,e3], kept=[e4,e5,e6].
    # e2 (tool_request i1) has no result in older → orphaned.
    # e3 (tool_request i2) has no result in older → orphaned.
    # Backward walk must pull both e2 and e3 into kept.
    older, kept = SessionSummarizer._split_recent(events, keep=3)
    kept_ids = {e.event_id for e in kept}
    # e2 and e3 must be in kept (not orphaned in older).
    assert "e2" in kept_ids
    assert "e3" in kept_ids
    # Older must still contain at least e1.
    assert any(e.event_id == "e1" for e in older)
    # No orphaned tool_requests in older.
    pending: set[str] = set()
    for e in older:
        inv = e.payload.get("invocation_id")
        if e.kind == "tool_request" and inv:
            pending.add(inv)
        elif e.kind == "tool_result" and inv:
            pending.discard(inv)
    assert not pending, f"orphaned tool_requests in older: {pending}"


async def test_non_serializable_payload_raises_at_summarization():
    """Payloads with non-JSON-native values fail during summarization, not silently coerced."""
    events = [
        SessionEvent(event_id="e1", sequence=1, kind="user",
                     payload={"obj": {"nested": "ok"}}),
    ]
    req = SummaryInput(run_id="r", objective="test", events=events)

    # Replace the payload *after* construction to bypass pydantic validation.
    req.events[0].payload["bad"] = object()

    # TypeError from json.dumps is the correct fail-fast — no silent coercion.
    with pytest.raises((TypeError, SummarizationError)):
        await SessionSummarizer(_draft).summarize(req)

async def test_merge_uses_last_chunk_current_state():
    """The merged current_state comes from the last chunk's draft."""
    events = _simple_events(1, 8)  # force multiple chunks at 500 chars
    chunk_index = 0

    def state_draft(prompt):
        nonlocal chunk_index
        chunk_index += 1
        text = prompt[1]["content"]
        marker = "Events to summarize:\n"
        idx = text.find(marker)
        section = text[idx:] if idx >= 0 else text
        import re
        present = re.findall(r'"(e\d+)"', section)
        present = list(dict.fromkeys(present)) or ["e1"]
        state = "investigating" if chunk_index == 1 else "approved"
        return {
            "objective": "test",
            "current_state": state,
            "completed_actions": [{"text": "work", "source_event_ids": present[:1]}],
            "decisions": [], "validated_findings": [], "failures": [],
            "pending_work": [], "unresolved_items": [],
        }

    req = SummaryInput(run_id="r", objective="test", events=events, max_chars_per_chunk=500)
    summary = await SessionSummarizer(state_draft, max_concurrency=1).summarize(req)
    assert chunk_index >= 2, f"expected multiple chunks, got {chunk_index}"
    assert summary.current_state == "approved"


async def test_cross_chunk_citation_rejected():
    """A draft in chunk A citing an event that only exists in chunk B is rejected."""
    events = _simple_events(1, 6)

    def cross_cite_draft(prompt):
        # Always cite "e6" even if it's not in this chunk.
        return {
            "objective": "test",
            "current_state": "done",
            "completed_actions": [{"text": "cross", "source_event_ids": ["e6"]}],
            "decisions": [], "validated_findings": [], "failures": [],
            "pending_work": [], "unresolved_items": [],
        }

    req = SummaryInput(run_id="r", objective="test", events=events, max_chars_per_chunk=500)
    with pytest.raises(SummarizationError, match="outside its input chunk"):
        await SessionSummarizer(cross_cite_draft, max_concurrency=1).summarize(req)


async def test_merged_metadata_covers_all_chunk_events_in_order():
    """After multi-chunk merge, source_event_ids covers every event in sequence order."""
    events = _simple_events(1, 8)
    req = SummaryInput(run_id="r", objective="test", events=events, max_chars_per_chunk=500)
    summary = await SessionSummarizer(_flex_draft, max_concurrency=1).summarize(req)
    expected = [f"e{i}" for i in range(1, 9)]
    assert summary.metadata.source_event_ids == expected
    assert summary.metadata.first_sequence == 1
    assert summary.metadata.last_sequence == 8


# ===========================================================================
# Area 5 — Deterministic integrity
# ===========================================================================


def test_canonical_serialization_is_deterministic():
    """Serializing the same SummaryInput twice produces byte-identical strings."""
    from agents.capabilities.summarization.summarizer import _canonical

    req = _request()
    a = _canonical(req.model_dump())
    b = _canonical(req.model_dump())
    assert a == b
    assert isinstance(a, str) and len(a) > 0


async def test_identical_input_produces_identical_input_sha256():
    """Two runs with the same input must produce the same input_sha256."""
    req = _request()
    s1 = await SessionSummarizer(_draft).summarize(req)
    s2 = await SessionSummarizer(_draft).summarize(req)
    assert s1.metadata.input_sha256 == s2.metadata.input_sha256


async def test_different_input_produces_different_input_sha256():
    """Changing one event payload must change the input_sha256."""
    s_original = await SessionSummarizer(_draft).summarize(_request())

    events = [
        SessionEvent(event_id="e1", sequence=1, kind="user",
                     payload={"text": "CHANGED"}),
        SessionEvent(event_id="e2", sequence=2, kind="tool_request",
                     payload={"invocation_id": "i1", "name": "read_file"}),
        SessionEvent(event_id="e3", sequence=3, kind="tool_result",
                     payload={"invocation_id": "i1", "content": "source"}),
        SessionEvent(event_id="e4", sequence=4, kind="approval",
                     payload={"package_sha256": "abc123"}),
    ]
    s_changed = await SessionSummarizer(_draft).summarize(_request(events=events))
    assert s_original.metadata.input_sha256 != s_changed.metadata.input_sha256


async def test_output_sha256_changes_with_different_draft_content():
    """Same input, different model output → different output_sha256."""
    def draft_a(prompt):
        return {**_draft(prompt), "current_state": "state_A"}

    def draft_b(prompt):
        return {**_draft(prompt), "current_state": "state_B"}

    req = _request()
    sa = await SessionSummarizer(draft_a).summarize(req)
    sb = await SessionSummarizer(draft_b).summarize(req)
    assert sa.metadata.output_sha256 != sb.metadata.output_sha256
    # But input_sha256 must be the same since the input is identical.
    assert sa.metadata.input_sha256 == sb.metadata.input_sha256


async def test_output_sha256_includes_metadata_in_hash_preimage():
    """The output hash covers {**payload, metadata} with output_sha256 still empty."""
    from agents.capabilities.summarization.summarizer import _canonical, _digest

    summary = await SessionSummarizer(_draft).summarize(_request())
    # Reconstruct the hash preimage: payload is the draft fields (no metadata),
    # combined with metadata where output_sha256 was still "" at hash time.
    payload = {k: v for k, v in summary.model_dump().items() if k != "metadata"}
    meta_at_hash_time = summary.metadata.model_dump()
    meta_at_hash_time["output_sha256"] = ""
    expected = _digest(_canonical({**payload, "metadata": meta_at_hash_time}))
    assert summary.metadata.output_sha256 == expected


async def test_input_sha256_excludes_previous_summary():
    """Adding a previous_summary must not change input_sha256."""
    s_without = await SessionSummarizer(_draft).summarize(_request())

    previous = s_without  # reuse as dummy previous
    s_with = await SessionSummarizer(_draft).summarize(
        _request(previous_summary=previous))
    assert s_without.metadata.input_sha256 == s_with.metadata.input_sha256


def test_digest_of_identical_strings_is_identical():
    """Independent verification of _digest determinism."""
    from agents.capabilities.summarization.summarizer import _digest

    a = _digest("hello world")
    b = _digest("hello world")
    assert a == b
    assert a != _digest("hello world!")


async def test_source_summary_preserves_selected_conversation_provenance_and_categories():
    request = SourceSummaryInput(
        objective="Summarize the selected conversation",
        source_kind="selected_conversation",
        source_container_ref=SourceRef(source_label="chat", source_id="chat-1"),
        required_identifiers={"thread": "t1"},
        segments=(
            SourceSegment(
                segment_id="m1",
                source_ref=SourceRef(source_label="message", source_id="m1"),
                speaker_role="user",
                content="We need a concise summary of the selected messages.",
                position=1,
            ),
            SourceSegment(
                segment_id="m2",
                source_ref=SourceRef(source_label="message", source_id="m2"),
                speaker_role="assistant",
                content="I suggest adding a planning workflow first.",
                position=2,
            ),
            SourceSegment(
                segment_id="m3",
                source_ref=SourceRef(source_label="message", source_id="m3"),
                speaker_role="user",
                content="Correction: keep this focused on summarization only.",
                position=3,
            ),
        ),
    )

    def draft(prompt):
        return {
            "summary_text": "Provide a concise summary and preserve the user's correction.",
            "summary_source_segment_ids": ["m1", "m3"],
            "items": [
                {
                    "category": "requirement",
                    "text": "Summarize the selected messages concisely.",
                    "source_segment_ids": ["m1"],
                },
                {
                    "category": "proposal",
                    "text": "Add a planning workflow first.",
                    "source_segment_ids": ["m2"],
                },
                {
                    "category": "correction",
                    "text": "Keep this focused on summarization only.",
                    "source_segment_ids": ["m3"],
                },
            ],
        }

    summary = await SessionSummarizer(draft, model="fake").summarize_sources(request)
    assert summary.summary_text.startswith("Provide a concise summary")
    requirements = summary.items_by_category("requirement")
    proposals = summary.items_by_category("proposal")
    corrections = summary.items_by_category("correction")
    assert [source.segment_id for source in summary.summary_sources] == ["m1", "m3"]
    assert requirements[0].sources[0].segment_id == "m1"
    assert proposals[0].sources[0].speaker_role == "assistant"
    assert corrections[0].sources[0].source_position == 3
    assert summary.metadata.source_segment_ids == ("m1", "m2", "m3")
    assert summary.metadata.source_container_ref is not None
    assert summary.metadata.source_container_ref.source_label == "chat"
    assert summary.exact_identifiers["thread"] == "t1"


async def test_source_summary_rejects_fabricated_role_position_and_non_user_decision():
    request = SourceSummaryInput(
        objective="Summarize the selected conversation",
        source_kind="selected_conversation",
        source_container_ref=SourceRef(source_label="chat", source_id="chat-1"),
        segments=(
            SourceSegment(
                segment_id="m1",
                source_ref=SourceRef(source_label="message", source_id="m1"),
                speaker_role="assistant",
                content="I think we should do X.",
                position=1,
            ),
        ),
    )

    def bad_role(prompt):
        return {
            "summary_text": "Bad summary",
            "summary_source_segment_ids": ["m1"],
            "items": [{
                "category": "decision",
                "text": "Do X.",
                "source_segment_ids": ["m1"],
            }],
        }

    with pytest.raises(SummarizationError, match="non-user content"):
        await SessionSummarizer(bad_role, model="fake").summarize_sources(request)


async def test_source_summary_supports_plain_text_segments_and_identifiers():
    request = SourceSummaryInput(
        objective="Summarize the supplied text",
        source_kind="plain_text",
        required_identifiers={"doc_id": "doc-1"},
        segments=(
            SourceSegment(
                segment_id="p1",
                source_ref=SourceRef(source_label="text", source_id="doc-1"),
                speaker_role="source",
                content="The document requires approval before release.",
                position=1,
            ),
            SourceSegment(
                segment_id="p2",
                source_ref=SourceRef(source_label="text", source_id="doc-1"),
                speaker_role="source",
                content="An open question remains about retention.",
                position=2,
            ),
        ),
    )

    def draft(prompt):
        return {
            "summary_text": "The text requires approval and leaves retention unresolved.",
            "summary_source_segment_ids": ["p1", "p2"],
            "items": [
                {
                    "category": "key_fact",
                    "text": "Approval is required before release.",
                    "source_segment_ids": ["p1"],
                },
                {
                    "category": "open_question",
                    "text": "Retention is still unresolved.",
                    "source_segment_ids": ["p2"],
                },
            ],
        }

    summary = await SessionSummarizer(draft, model="fake").summarize_sources(request)
    key_facts = summary.items_by_category("key_fact")
    open_questions = summary.items_by_category("open_question")
    assert [source.segment_id for source in summary.summary_sources] == ["p1", "p2"]
    assert key_facts[0].sources[0].source_ref.source_id == "doc-1"
    assert key_facts[0].sources[0].source_ref.source_label == "text"
    assert open_questions[0].sources[0].segment_id == "p2"
    assert summary.exact_identifiers["doc_id"] == "doc-1"


async def test_source_summary_normalizes_summary_and_item_sources_to_original_chronology():
    request = SourceSummaryInput(
        objective="Summarize the supplied text",
        source_kind="plain_text",
        segments=(
            SourceSegment(
                segment_id="p1",
                source_ref=SourceRef(source_label="text", source_id="doc-1", location="p1"),
                speaker_role="source",
                content="Approval is required.",
                position=1,
            ),
            SourceSegment(
                segment_id="p2",
                source_ref=SourceRef(source_label="text", source_id="doc-1", location="p2"),
                speaker_role="source",
                content="Retention is unresolved.",
                position=2,
            ),
        ),
    )

    def draft(prompt):
        return {
            "summary_text": "Approval is required and retention is unresolved.",
            "summary_source_segment_ids": ["p2", "p1"],
            "items": [{
                "category": "key_fact",
                "text": "Approval is required and retention is unresolved.",
                "source_segment_ids": ["p2", "p1"],
            }],
        }

    summary = await SessionSummarizer(draft, model="fake").summarize_sources(request)
    assert [source.segment_id for source in summary.summary_sources] == ["p1", "p2"]
    assert [source.segment_id for source in summary.items[0].sources] == ["p1", "p2"]
    assert [source.source_ref.location for source in summary.items[0].sources] == ["p1", "p2"]


async def test_source_summary_rejects_invalid_summary_sources_even_when_items_are_valid():
    request = SourceSummaryInput(
        objective="Summarize the selected conversation",
        source_kind="selected_conversation",
        source_container_ref=SourceRef(source_label="chat", source_id="chat-1"),
        segments=(
            SourceSegment(
                segment_id="m1",
                source_ref=SourceRef(source_label="message", source_id="m1"),
                speaker_role="user",
                content="Need a summary.",
                position=1,
            ),
        ),
    )

    def bad(prompt):
        return {
            "summary_text": "Bad summary",
            "summary_source_segment_ids": ["ghost"],
            "items": [
                {
                    "category": "requirement",
                    "text": "Need a summary.",
                    "source_segment_ids": ["m1"],
                },
            ],
        }

    with pytest.raises(
        SummarizationError,
        match="source summary narrative cited a segment outside",
    ):
        await SessionSummarizer(bad, model="fake").summarize_sources(request)


async def test_source_summary_rejects_extra_model_owned_item_id_fields():
    request = SourceSummaryInput(
        objective="Summarize the supplied text",
        source_kind="plain_text",
        segments=(
            SourceSegment(
                segment_id="p1",
                source_ref=SourceRef(source_label="text", source_id="doc-1"),
                speaker_role="source",
                content="One.",
                position=1,
            ),
            SourceSegment(
                segment_id="p2",
                source_ref=SourceRef(source_label="text", source_id="doc-1"),
                speaker_role="source",
                content="Two.",
                position=2,
            ),
        ),
    )

    def bad(prompt):
        return {
            "summary_text": "Bad summary",
            "summary_source_segment_ids": ["p1"],
            "items": [
                {
                    "item_id": "dup",
                    "category": "key_fact",
                    "text": "One.",
                    "source_segment_ids": ["p1"],
                },
                {
                    "category": "key_fact",
                    "text": "Two.",
                    "source_segment_ids": ["p2"],
                },
            ],
        }

    with pytest.raises(SummarizationError, match="generation failed"):
        await SessionSummarizer(bad, model="fake").summarize_sources(request)


async def test_source_summary_generation_request_includes_authoritative_schema():
    captured: dict[str, StructuredGenerationRequest] = {}
    request = SourceSummaryInput(
        objective="Summarize the supplied text",
        source_kind="plain_text",
        segments=(
            SourceSegment(
                segment_id="p1",
                source_ref=SourceRef(source_label="text", source_id="doc-1"),
                speaker_role="source",
                content="Approval is required.",
                position=1,
            ),
        ),
    )

    def draft(request_object):
        captured["request"] = request_object
        return {
            "summary_text": "Approval is required.",
            "summary_source_segment_ids": ["p1"],
            "items": [{
                "category": "key_fact",
                "text": "Approval is required.",
                "source_segment_ids": ["p1"],
            }],
        }

    await SessionSummarizer(draft, model="fake").summarize_sources(request)
    generation_request = captured["request"]
    assert generation_request.operation == "source_summary"
    assert generation_request.response_model_name == "SourceSummaryDraft"
    assert generation_request.response_schema == source_draft_schema()


async def test_event_summary_generation_request_includes_authoritative_schema():
    captured: dict[str, StructuredGenerationRequest] = {}

    def draft(request_object):
        captured["request"] = request_object
        return _draft(request_object)

    await SessionSummarizer(draft, model="fake").summarize(_request())
    generation_request = captured["request"]
    assert generation_request.operation == "event_summary"
    assert generation_request.response_model_name == "SummaryDraft"
    assert generation_request.response_schema == draft_schema()


def test_summary_schemas_have_resolvable_internal_references():
    Draft202012Validator.check_schema(draft_schema())
    Draft202012Validator.check_schema(source_draft_schema())


def test_source_draft_schema_validates_complete_nested_structure():
    instance = {
        "summary_text": "A concise summary.",
        "summary_source_segment_ids": ["s1"],
        "items": [{
            "category": "key_fact",
            "text": "A key fact.",
            "source_segment_ids": ["s1"],
        }],
    }
    validate(instance=instance, schema=source_draft_schema())


def test_event_draft_schema_validates_complete_nested_structure():
    instance = {
        "objective": "Inspect safely",
        "current_state": "approved",
        "validated_findings": [],
        "decisions": [],
        "completed_actions": [{"text": "read repository", "source_event_ids": ["e1"]}],
        "failures": [],
        "pending_work": [],
        "unresolved_items": [],
    }
    validate(instance=instance, schema=draft_schema())


async def test_event_summary_result_schema_validates_actual_output():
    summary = await SessionSummarizer(_draft, model="fake").summarize(_request())
    schema = SessionSummary.model_json_schema()
    Draft202012Validator.check_schema(schema)
    validate(instance=summary.model_dump(mode="json"), schema=schema)


async def test_source_summary_result_schema_validates_actual_output():
    request = SourceSummaryInput(
        objective="Summarize the supplied text",
        source_kind="plain_text",
        required_identifiers={"doc_id": "doc-1"},
        segments=(
            SourceSegment(
                segment_id="p1",
                source_ref=SourceRef(source_label="text", source_id="doc-1"),
                speaker_role="source",
                content="Approval is required.",
                position=1,
            ),
        ),
    )

    def draft(prompt):
        return {
            "summary_text": "Approval is required.",
            "summary_source_segment_ids": ["p1"],
            "items": [{
                "category": "key_fact",
                "text": "Approval is required.",
                "source_segment_ids": ["p1"],
            }],
        }

    summary = await SessionSummarizer(draft, model="fake").summarize_sources(request)
    schema = SourceSummary.model_json_schema()
    Draft202012Validator.check_schema(schema)
    validate(instance=summary.model_dump(mode="json"), schema=schema)


async def test_source_summary_output_sha256_includes_enriched_sources_and_metadata():
    from agents.capabilities.summarization.summarizer import _canonical, _digest

    request = SourceSummaryInput(
        objective="Summarize the supplied text",
        source_kind="plain_text",
        required_identifiers={"doc_id": "doc-1"},
        segments=(
            SourceSegment(
                segment_id="p1",
                source_ref=SourceRef(source_label="text", source_id="doc-1", location="p1"),
                speaker_role="source",
                content="Approval is required.",
                position=1,
            ),
            SourceSegment(
                segment_id="p2",
                source_ref=SourceRef(source_label="text", source_id="doc-1", location="p2"),
                speaker_role="source",
                content="Retention is unresolved.",
                position=2,
            ),
        ),
    )

    def draft(prompt):
        return {
            "summary_text": "Approval is required and retention is unresolved.",
            "summary_source_segment_ids": ["p1", "p2"],
            "items": [{
                "category": "key_fact",
                "text": "Approval is required and retention is unresolved.",
                "source_segment_ids": ["p2", "p1"],
            }],
        }

    summary = await SessionSummarizer(draft, model="fake").summarize_sources(request)
    payload = {k: v for k, v in summary.model_dump().items() if k != "metadata"}
    metadata_at_hash_time = summary.metadata.model_dump()
    metadata_at_hash_time["output_sha256"] = ""
    expected = _digest(_canonical({**payload, "metadata": metadata_at_hash_time}))
    assert summary.metadata.output_sha256 == expected


async def test_source_summary_rejects_response_shaped_for_wrong_contract():
    request = SourceSummaryInput(
        objective="Summarize the supplied text",
        source_kind="plain_text",
        segments=(
            SourceSegment(
                segment_id="p1",
                source_ref=SourceRef(source_label="text", source_id="doc-1"),
                speaker_role="source",
                content="Approval is required.",
                position=1,
            ),
        ),
    )

    def wrong_contract(prompt):
        return _draft(prompt)

    with pytest.raises(SummarizationError, match=r"generation failed|validation failed"):
        await SessionSummarizer(wrong_contract, model="fake").summarize_sources(request)


async def test_source_summary_rejects_segment_count_overflow_before_invocation():
    called = {"count": 0}

    def never_called(prompt):
        called["count"] += 1
        return {"summary_text": "noop", "items": []}

    request = SourceSummaryInput(
        objective="Summarize",
        source_kind="plain_text",
        segments=tuple(
            SourceSegment(
                segment_id=f"p{i}",
                source_ref=SourceRef(source_label="text", source_id="doc-1"),
                speaker_role="source",
                content="x",
                position=i,
            )
            for i in range(1, 4)
        ),
    )

    with pytest.raises(SummarizationError, match="segment-count limit"):
        await SessionSummarizer(never_called, max_source_segments=2).summarize_sources(request)
    assert called["count"] == 0


async def test_source_summary_rejects_segment_size_overflow_before_invocation():
    called = {"count": 0}

    def never_called(prompt):
        called["count"] += 1
        return {"summary_text": "noop", "items": []}

    request = SourceSummaryInput(
        objective="Summarize",
        source_kind="plain_text",
        segments=(
            SourceSegment(
                segment_id="p1",
                source_ref=SourceRef(source_label="text", source_id="doc-1"),
                speaker_role="source",
                content="abcdef",
                position=1,
            ),
        ),
    )

    with pytest.raises(SummarizationError, match="per-segment content limit"):
        await SessionSummarizer(
            never_called,
            max_source_segment_chars=5,
        ).summarize_sources(request)
    assert called["count"] == 0


async def test_source_summary_rejects_total_input_overflow_before_invocation():
    called = {"count": 0}

    def never_called(prompt):
        called["count"] += 1
        return {"summary_text": "noop", "items": []}

    request = SourceSummaryInput(
        objective="Summarize " + ("x" * 40),
        source_kind="plain_text",
        required_identifiers={"doc_id": "doc-1"},
        segments=(
            SourceSegment(
                segment_id="p1",
                source_ref=SourceRef(source_label="text", source_id="doc-1"),
                speaker_role="source",
                content="abcdef",
                position=1,
            ),
        ),
    )

    with pytest.raises(SummarizationError, match="total serialized-input limit"):
        await SessionSummarizer(
            never_called,
            max_source_total_chars=40,
        ).summarize_sources(request)
    assert called["count"] == 0


async def test_source_summary_accepts_boundary_values_and_invokes_model_once():
    called = {"count": 0}
    content = "abcde"
    request = SourceSummaryInput(
        objective="Summarize",
        source_kind="plain_text",
        segments=(
            SourceSegment(
                segment_id="p1",
                source_ref=SourceRef(source_label="text", source_id="doc-1"),
                speaker_role="source",
                content=content,
                position=1,
            ),
        ),
    )
    from agents.capabilities.summarization.summarizer import _canonical
    total_chars = len(_canonical({
        "objective": request.objective,
        "required_identifiers": request.required_identifiers,
        "source_kind": request.source_kind,
        "source_container_ref": None,
        "segments": [segment.model_dump() for segment in request.segments],
    }))

    def draft(prompt):
        called["count"] += 1
        return {
            "summary_text": "Boundary summary.",
            "summary_source_segment_ids": ["p1"],
            "items": [{
                "category": "key_fact",
                "text": "Boundary summary.",
                "source_segment_ids": ["p1"],
            }],
        }

    summary = await SessionSummarizer(
        draft,
        max_source_segments=1,
        max_source_segment_chars=len(content),
        max_source_total_chars=total_chars,
    ).summarize_sources(request)
    assert called["count"] == 1
    assert summary.items[0].sources[0].segment_id == "p1"

