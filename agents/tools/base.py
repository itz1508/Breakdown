"""Base tool definition for all Breakdown agent tools.

No SDK dependency — works with any OpenAI-compatible client.
to_dict() returns OpenAI function-calling format.
"""

from dataclasses import dataclass
from typing import Any


@dataclass
class Tool:
    """Base class for all agent tools."""

    name: str
    description: str
    input_schema: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        """Convert to OpenAI-compatible function-calling format."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.input_schema,
            },
        }

    async def execute(self, **kwargs: Any) -> str:
        """Execute the tool with provided parameters."""
        raise NotImplementedError("Tool subclasses must implement execute method")
