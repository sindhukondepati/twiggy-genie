"""Official MCP Python SDK Streamable HTTP client bridge for the agent."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import McpHttpClientFactory, create_mcp_http_client


class MCPClientError(Exception):
    """Raised when an MCP tool call or transport operation fails."""


def _parse_tool_result(is_error: bool, text: str) -> dict[str, Any]:
    candidate = text
    if is_error and ": {" in text:
        candidate = text.split(": ", 1)[1]
    try:
        parsed = json.loads(candidate)
    except (ValueError, TypeError):
        parsed = {"message": text} if not is_error else {"error": {"code": "TOOL_ERROR", "message": text}}
    if not isinstance(parsed, dict):
        parsed = {"result": parsed}
    return parsed


class MCPStreamableClient:
    """Thin client wrapper calling the existing `/mcp` server over Streamable HTTP."""

    def __init__(
        self,
        server_url: str,
        bearer_token: str,
        *,
        timeout: float = 30.0,
        httpx_client_factory: McpHttpClientFactory | None = None,
    ) -> None:
        self.server_url = server_url
        self.bearer_token = bearer_token
        self.timeout = timeout
        self._httpx_client_factory = httpx_client_factory or create_mcp_http_client

    @asynccontextmanager
    async def open_session(self) -> AsyncIterator[ClientSession]:
        headers = {"Authorization": f"Bearer {self.bearer_token}"}
        async with self._httpx_client_factory(
            headers=headers,
            timeout=httpx.Timeout(self.timeout),
        ) as http_client:
            async with streamable_http_client(
                self.server_url,
                http_client=http_client,
            ) as (read, write, _):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    yield session

    @staticmethod
    async def list_tool_definitions(session: ClientSession) -> list[dict[str, Any]]:
        result = await session.list_tools()
        return [
            {
                "name": tool.name,
                "description": tool.description or "",
                "inputSchema": tool.inputSchema or {"type": "object", "properties": {}},
            }
            for tool in result.tools
        ]

    @staticmethod
    async def call_tool(
        session: ClientSession,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> tuple[bool, dict[str, Any]]:
        try:
            res = await session.call_tool(tool_name, arguments)
        except Exception as exc:
            raise MCPClientError(f"Failed calling MCP tool '{tool_name}': {exc}") from exc

        text = ""
        if res.content:
            first = res.content[0]
            text = getattr(first, "text", str(first))
        is_error = bool(res.isError)
        return is_error, _parse_tool_result(is_error, text)


def make_asgi_httpx_factory(app: Any, base_url: str = "http://localhost:8000") -> McpHttpClientFactory:
    """Create an httpx client factory targeting an in-process FastAPI ASGI app (used in tests)."""

    def _factory(
        headers: dict[str, str] | None = None,
        timeout: httpx.Timeout | None = None,
        auth: httpx.Auth | None = None,
    ) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url=base_url,
            headers=headers,
            timeout=timeout or httpx.Timeout(30.0),
            auth=auth,
        )

    return _factory
