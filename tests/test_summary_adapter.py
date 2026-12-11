from __future__ import annotations

import json

from agents.capabilities.summarization import SessionSummarizer
from agents.workflow.session_summary import SessionSummaryAdapter


async def test_summary_adapter_persists_derived_source_range(memory_db):
    from tests.test_summarization import _draft, _request

    adapter = SessionSummaryAdapter(SessionSummarizer(_draft), memory_db, "project")
    summary = await adapter.create_summary(_request())
    assert summary.metadata is not None
    record = memory_db.get(
        "project", f"/runs/run1/summaries/{summary.metadata.input_sha256}.json",
    )
    assert record.provenance == "summary"
    assert record.source_refs["first_sequence"] == 1
    assert record.source_refs["last_sequence"] == 4
    assert record.source_refs["source_event_ids"] == ["e1", "e2", "e3", "e4"]
    assert json.loads(record.content)["exact_identifiers"]["package_sha256"] == "abc123"
    # Same covered source range reuses a derived path, preserving its revision history.
    await adapter.create_summary(_request())
    assert memory_db.get(
        "project", f"/runs/run1/summaries/{summary.metadata.input_sha256}.json",
    ).revision == 2
