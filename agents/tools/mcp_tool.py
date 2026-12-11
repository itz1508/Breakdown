"""MCP client wrapper with structured errors and explicit model restrictions."""

from typing import TYPE_CHECKING, Any

from agents._support import error, invoke, provider_error

from .base import Tool

if TYPE_CHECKING:
    from ..utils.connections import MCPConnection


class MCPTool(Tool):
    """An application-authorized wrapper around one registered MCP operation.

    A discovered tool schema is not user approval. MCP tools are restricted by
    default and must be explicitly allowed by the application/session contract.
    """

    model_allowed = False

    def __init__(
        self,
        name: str,
        description: str,
        input_schema: dict[str, Any],
        connection: "MCPConnection",
        *,
        timeout: float = 30.0,
        max_result_chars: int = 50_000,
    ) -> None:
        super().__init__(name=name, description=description, input_schema=input_schema)
        self.connection = connection
        self.timeout = timeout
        self.max_result_chars = max_result_chars

    async def execute(self, **kwargs: Any) -> str:
        """Delegate execution and preserve the distinction between content and failure."""
        try:
            result = await invoke(
                self.connection.call_tool,
                self.name,
                arguments=kwargs,
                timeout=self.timeout,
            )
            if hasattr(result, "isError") and result.isError:
                return error("tool_error", "MCP server reported an execution error")
            if hasattr(result, "content") and result.content:
                for item in result.content:
                    if getattr(item, "type", None) == "text":
                        text = item.text
                        if not isinstance(text, str) or not text:
                            return error("invalid_result", "MCP text content must be nonempty text")
                        return text[:self.max_result_chars]
            return error("invalid_result", "MCP returned no supported text content")
        except Exception as exc:
            return provider_error(exc)

