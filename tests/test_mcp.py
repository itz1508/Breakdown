from __future__ import annotations

import pytest

from agents.utils import create_mcp_connection
from agents.utils.connections import MCPConnectionSSE, MCPConnectionStdio


@pytest.mark.parametrize(
    ("config", "expected"),
    [
        ({"type": "stdio", "command": "python", "args": []}, MCPConnectionStdio),
        ({"type": "stdio", "command": "python"}, MCPConnectionStdio),
        ({"type": "sse", "url": "https://example.com"}, MCPConnectionSSE),
    ],
)
def test_supported_mcp_connections(config, expected):
    assert isinstance(create_mcp_connection(config), expected)


@pytest.mark.parametrize("config", [
    {"type": "stdio"}, {"type": "sse"}, {"type": "unknown"},
])
def test_invalid_mcp_connections(config):
    with pytest.raises(ValueError):
        create_mcp_connection(config)
