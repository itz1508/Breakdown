"""Persist derived session context without replacing authoritative workflow history."""

from __future__ import annotations

import asyncio

from agents.capabilities.summarization import SessionSummarizer, SummaryInput
from system.memory import MemoryNotFoundError, MemoryStore


class SessionSummaryAdapter:
    def __init__(self, summarizer: SessionSummarizer, memory: MemoryStore, store_id: str) -> None:
        self.summarizer = summarizer
        self.memory = memory
        self.store_id = store_id

    async def create_summary(self, request: SummaryInput):
        summary = await self.summarizer.summarize(request)
        assert summary.metadata is not None
        path = f"/runs/{request.run_id}/summaries/{summary.metadata.input_sha256}.json"
        source_refs = {
            "run_id": request.run_id,
            "summary_id": summary.metadata.summary_id,
            "first_sequence": summary.metadata.first_sequence,
            "last_sequence": summary.metadata.last_sequence,
            "source_event_ids": summary.metadata.source_event_ids,
            "input_sha256": summary.metadata.input_sha256,
            "derived": True,
        }

        def persist() -> None:
            try:
                existing = self.memory.get(self.store_id, path)
            except MemoryNotFoundError:
                self.memory.create_memory(
                    self.store_id, path, summary.model_dump_json(),
                    provenance="summary", source_refs=source_refs,
                )
            else:
                self.memory.update_memory(
                    self.store_id, path, summary.model_dump_json(),
                    expected_content_sha256=existing.content_sha256,
                    provenance="summary", source_refs=source_refs,
                )

        await asyncio.to_thread(persist)
        return summary
