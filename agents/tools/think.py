"""Ephemeral scratchpad; deliberately separate from native model thinking and memory."""

from __future__ import annotations

from agents._support import bounded_text, dumps, error

from .base import Tool


class ThinkTool(Tool):
    """Return a non-authoritative thought without persistence or external action."""

    max_thought_chars = 8_000

    def __init__(self) -> None:
        super().__init__(
            name="think",
            description=(
                "Record an ephemeral reasoning note before acting. This does not obtain "
                "information, configure native model thinking, access memory, or modify "
                "state. The thought exists only in the current tool call and result. It is "
                "not a fact and must never be treated as evidence or durable working memory."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "thought": {
                        "type": "string",
                        "description": "A non-empty, transient note; never a source of fact.",
                        "minLength": 1,
                        "maxLength": self.max_thought_chars,
                    }
                },
                "required": ["thought"],
                "additionalProperties": False,
            },
        )

    async def execute(self, thought: str) -> str:
        if not isinstance(thought, str) or not thought.strip():
            return error("invalid_input", "thought must be a non-empty string")
        text, truncated = bounded_text(thought.strip(), self.max_thought_chars, field="thought")
        return dumps({
            "thought": text,
            "persisted": False,
            "authoritative": False,
            "truncated": truncated,
        })
