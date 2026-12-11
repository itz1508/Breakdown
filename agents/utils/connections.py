"""MCP server connection handling.

Two transport types:
- Stdio: spawn a local subprocess, communicate via stdin/stdout
- SSE: connect to a remote HTTP server via Server-Sent Events

No mcp package required. Stdio uses subprocess, SSE uses requests.
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import threading
import uuid
from abc import ABC, abstractmethod
from contextlib import AsyncExitStack
from typing import Any

from ..tools.mcp_tool import MCPTool


class _ToolInfo:
    def __init__(self, name: str, description: str, input_schema: dict[str, Any]) -> None:
        self.name = name
        self.description = description
        self.input_schema = input_schema


class _CallResult:
    def __init__(self, text: str) -> None:
        self.content = [_TextContent(text)]


class _TextContent:
    def __init__(self, text: str) -> None:
        self.type = "text"
        self.text = text


class MCPConnection(ABC):
    """Base class for MCP server connections."""

    def __init__(self) -> None:
        self._tools: list[_ToolInfo] = []

    @abstractmethod
    async def _connect(self) -> None: ...

    @abstractmethod
    async def _disconnect(self) -> None: ...

    @abstractmethod
    async def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> _CallResult: ...

    async def list_tools(self) -> list[_ToolInfo]:
        return self._tools

    async def __aenter__(self) -> MCPConnection:
        await self._connect()
        return self


class MCPConnectionStdio(MCPConnection):
    """MCP connection over stdio — spawns a local subprocess."""

    def __init__(self, command: str, args: list[str] | None = None, env: dict[str, str] | None = None) -> None:
        super().__init__()
        self.command = command
        self.args = args or []
        self.env = env
        self._process: subprocess.Popen | None = None
        self._lock = threading.Lock()

    async def _connect(self) -> None:
        def _start() -> None:
            import os
            self._process = subprocess.Popen(
                [self.command, *self.args],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                env={**os.environ, **(self.env or {})}, text=True,
            )
            self._send_request("initialize", {
                "protocolVersion": "2024-11-05", "capabilities": {},
                "clientInfo": {"name": "breakdown", "version": "1.0"},
            })
            result = self._send_request("tools/list", {})
            for t in result.get("tools", []):
                self._tools.append(_ToolInfo(
                    name=t["name"],
                    description=t.get("description", f"MCP tool: {t['name']}"),
                    input_schema=t.get("inputSchema", {"type": "object", "properties": {}}),
                ))
        await asyncio.to_thread(_start)

    async def _disconnect(self) -> None:
        def _stop() -> None:
            if self._process:
                try:
                    self._process.stdin.close()
                    self._process.wait(timeout=3)
                except Exception:
                    self._process.kill()
                self._process = None
        await asyncio.to_thread(_stop)

    def _send_request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            req = json.dumps({"jsonrpc": "2.0", "id": uuid.uuid4().hex, "method": method, "params": params})
            self._process.stdin.write(req + "\n")
            self._process.stdin.flush()
            response = json.loads(self._process.stdout.readline())
            if "error" in response:
                raise RuntimeError(f"MCP error: {response['error']}")
            return response.get("result", {})

    async def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> _CallResult:
        def _call() -> _CallResult:
            result = self._send_request("tools/call", {"name": tool_name, "arguments": arguments})
            text = next((c["text"] for c in result.get("content", []) if c.get("type") == "text"), str(result))
            return _CallResult(text)
        return await asyncio.to_thread(_call)


    async def __aexit__(self, *_: object) -> None:
        await self._disconnect()


class MCPConnectionSSE(MCPConnection):
    """MCP connection over HTTP SSE — connects to a remote server. Requires requests."""

    def __init__(self, url: str, headers: dict[str, str] | None = None) -> None:
        super().__init__()
        self.url = url.rstrip("/")
        self.headers = headers or {}

    async def _connect(self) -> None:
        def _init() -> None:
            try:
                import requests
            except ImportError:
                raise ImportError("requests is required for SSE MCP connections")
            requests.post(
                f"{self.url}/initialize",
                json={"protocolVersion": "2024-11-05", "capabilities": {},
                      "clientInfo": {"name": "breakdown", "version": "1.0"}},
                headers=self.headers, timeout=10,
            ).raise_for_status()
            tools_resp = requests.get(f"{self.url}/tools/list", headers=self.headers, timeout=10)
            tools_resp.raise_for_status()
            for t in tools_resp.json().get("tools", []):
                self._tools.append(_ToolInfo(
                    name=t["name"],
                    description=t.get("description", f"MCP tool: {t['name']}"),
                    input_schema=t.get("inputSchema", {"type": "object", "properties": {}}),
                ))
        await asyncio.to_thread(_init)

    async def _disconnect(self) -> None:
        pass  # HTTP is stateless

    async def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> _CallResult:
        def _call() -> _CallResult:
            import requests
            resp = requests.post(
                f"{self.url}/tools/call",
                json={"name": tool_name, "arguments": arguments},
                headers=self.headers, timeout=30,
            )
            resp.raise_for_status()
            text = next(
                (c["text"] for c in resp.json().get("content", []) if c.get("type") == "text"),
                str(resp.json()),
            )
            return _CallResult(text)
        return await asyncio.to_thread(_call)



def create_mcp_connection(config: dict[str, Any]) -> MCPConnection:
    """Factory — create the right connection type from a config dict."""
    conn_type = config.get("type", "stdio").lower()
    if conn_type == "stdio":
        if not config.get("command"):
            raise ValueError("command is required for stdio connections")
        return MCPConnectionStdio(
            command=config["command"],
            args=config.get("args") or [],
            env=config.get("env"),
        )
    if conn_type == "sse":
        if not config.get("url"):
            raise ValueError("url is required for sse connections")
        return MCPConnectionSSE(url=config["url"], headers=config.get("headers"))
    raise ValueError(f"unsupported connection type: {conn_type!r}")


async def setup_mcp_connections(
    mcp_servers: list[dict[str, Any]] | None,
    stack: AsyncExitStack,
) -> list[MCPTool]:
    """Connect to MCP servers and return discovered tools.

    Config dict keys:
      stdio: type, command, args, env
      sse:   type, url, headers
    """
    if not mcp_servers:
        return []
    mcp_tools: list[MCPTool] = []
    for config in mcp_servers:
        try:
            connection = create_mcp_connection(config)
            await stack.enter_async_context(connection)
            for tool_info in await connection.list_tools():
                mcp_tools.append(MCPTool(
                    name=tool_info.name,
                    description=tool_info.description,
                    input_schema=tool_info.input_schema,
                    connection=connection,
                ))
        except Exception as exc:
            print(f"Error setting up MCP server {config.get('type', '?')}: {exc}")
    print(f"Loaded {len(mcp_tools)} MCP tools from {len(mcp_servers)} servers.")
    return mcp_tools

