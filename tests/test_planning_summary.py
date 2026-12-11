from __future__ import annotations

import pytest

from agents.capabilities.planning import (
    PlanningConversationSummarizer,
    PlanningSummarizationError,
)
from workflow.planning import (
    ConversationMessage,
    ConversationSelection,
    ConversationSnapshot,
    PlanningRequest,
    SourceRef,
    SummaryItem,
)


def _request() -> PlanningRequest:
    return PlanningRequest(
        objective="Plan the reporting workflow",
        selection_mode="recommendation",
        conversation_selection=ConversationSelection(selected_source_ids=["m1", "m2"]),
    )


def _snapshot() -> ConversationSnapshot:
    return ConversationSnapshot(
        selection=_request().conversation_selection,
        messages=[
            ConversationMessage(
                message_id="m1",
                source_ref=SourceRef(source_type="conversation", source_id="m1"),
                speaker="user",
                content="We need a planning-first product.",
                selected_position=1,
            ),
            ConversationMessage(
                message_id="m2",
                source_ref=SourceRef(source_type="conversation", source_id="m2"),
                speaker="assistant",
                content="I will summarize the current requirements.",
                selected_position=2,
            ),
        ],
    )


async def test_planning_summarizer_accepts_in_snapshot_sources():
    async def summarize(request, snapshot):
        return {
            "requirements": [
                {
                    "item_id": "req_1",
                    "text": "Planning stops before repository mutation.",
                    "source_message_ids": ["m1"],
                },
            ],
        }

    summary = await PlanningConversationSummarizer(summarize).summarize(_request(), _snapshot())
    assert summary.requirements[0].item_id == "req_1"


async def test_planning_summarizer_rejects_out_of_snapshot_sources():
    async def summarize(request, snapshot):
        return {
            "requirements": [
                SummaryItem(
                    item_id="req_1",
                    text="Planning requires selected-turn provenance.",
                    source_message_ids=["m3"],
                ),
            ],
        }

    with pytest.raises(PlanningSummarizationError, match="outside the selected snapshot"):
        await PlanningConversationSummarizer(summarize).summarize(_request(), _snapshot())
