"""Planning-focused summarization over the selected conversation snapshot."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any

from agents._support import invoke
from workflow.planning.contracts import (
    ConversationSnapshot,
    ConversationSummary,
    PlanningRequest,
)

SummarizeFunction = Callable[
    [PlanningRequest, ConversationSnapshot],
    ConversationSummary
    | dict[str, Any]
    | str
    | Awaitable[ConversationSummary | dict[str, Any] | str],
]


class PlanningSummarizationError(RuntimeError):
    """Planning summary generation failed or violated snapshot provenance."""


class PlanningConversationSummarizer:
    def __init__(self, summarize_fn: SummarizeFunction, *, timeout: float = 30.0) -> None:
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        self.summarize_fn = summarize_fn
        self.timeout = timeout

    async def summarize(
        self,
        request: PlanningRequest,
        snapshot: ConversationSnapshot,
    ) -> ConversationSummary:
        try:
            result = await invoke(
                self.summarize_fn,
                request,
                snapshot,
                timeout=self.timeout,
            )
            if isinstance(result, str):
                result = json.loads(result)
            summary = (
                result
                if isinstance(result, ConversationSummary)
                else ConversationSummary.model_validate(result)
            )
        except Exception as exc:
            raise PlanningSummarizationError(
                f"planning summary generation failed: {type(exc).__name__}",
            ) from exc
        allowed = {message.message_id for message in snapshot.messages}
        for item in summary.all_items():
            if not set(item.source_message_ids).issubset(allowed):
                raise PlanningSummarizationError(
                    "planning summary cited a message outside the selected snapshot",
                )
        return summary
