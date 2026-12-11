"""SDK-agnostic tools. SQLWriteTool is application-internal, not model-authorized."""

from .base import Tool
from .code_execution import CodeExecutionTool
from .mcp_tool import MCPTool
from .sql_read_file import SQLReadFile
from .sql_write import SQLWriteTool
from .think import ThinkTool
from .web_fetch import WebFetchTool
from .web_search import WebSearchTool

# Application allowlists must be constructed per phase. This collection contains only
# side-effect-free or read-only building blocks and deliberately excludes SQLWriteTool.
MODEL_SAFE_TOOL_TYPES = (
    ThinkTool,
    SQLReadFile,
    WebSearchTool,
    WebFetchTool,
)

__all__ = [
    "MODEL_SAFE_TOOL_TYPES",
    "CodeExecutionTool",
    "MCPTool",
    "SQLReadFile",
    "SQLWriteTool",
    "ThinkTool",
    "Tool",
    "WebFetchTool",
    "WebSearchTool",
]

