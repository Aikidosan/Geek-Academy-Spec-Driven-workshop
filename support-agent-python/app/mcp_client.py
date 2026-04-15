"""Async MCP client for the SupportOps server over Streamable HTTP."""

import json
import os
from typing import Any

import aiohttp


class McpClient:
    """Lightweight async client that calls MCP tools via JSON-RPC over HTTP."""

    def __init__(self, base_url: str | None = None) -> None:
        self._url = (
            base_url
            or os.getenv("MCP_SERVER_URL", "").strip()
            or "http://127.0.0.1:5058/mcp"
        )
        self._request_id = 0

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> dict:
        """Call an MCP tool and return the parsed result.

        Returns the parsed JSON from the tool's text content, or a dict with
        "error" if the call fails.
        """
        self._request_id += 1
        body = {
            "jsonrpc": "2.0",
            "id": self._request_id,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        }
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self._url,
                    json=body,
                    headers={
                        "Content-Type": "application/json",
                        "Accept": "application/json, text/event-stream",
                    },
                    timeout=aiohttp.ClientTimeout(total=15),
                ) as resp:
                    raw = await resp.text()
                    return self._parse_sse_response(raw)
        except Exception as exc:
            return {"error": f"MCP call failed: {exc}"}

    async def list_tools(self) -> list[dict]:
        """List available MCP tools."""
        self._request_id += 1
        body = {
            "jsonrpc": "2.0",
            "id": self._request_id,
            "method": "tools/list",
        }
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self._url,
                    json=body,
                    headers={
                        "Content-Type": "application/json",
                        "Accept": "application/json, text/event-stream",
                    },
                    timeout=aiohttp.ClientTimeout(total=10),
                ) as resp:
                    raw = await resp.text()
                    parsed = self._parse_sse_response(raw)
                    return parsed.get("tools", [])
        except Exception:
            return []

    @staticmethod
    def _parse_sse_response(raw: str) -> dict:
        """Parse an SSE-wrapped JSON-RPC response from the MCP server."""
        for line in raw.split("\n"):
            if line.startswith("data:"):
                payload = json.loads(line[5:])
                result = payload.get("result", {})
                # Extract text content from MCP tool result
                content = result.get("content", [])
                if content and isinstance(content, list):
                    text = content[0].get("text", "")
                    if text:
                        try:
                            return json.loads(text)
                        except (json.JSONDecodeError, ValueError):
                            return {"raw_text": text}
                return result
        # Fallback: try parsing the whole response as JSON-RPC
        try:
            payload = json.loads(raw)
            return payload.get("result", {})
        except (json.JSONDecodeError, ValueError):
            return {"error": "Could not parse MCP response"}
