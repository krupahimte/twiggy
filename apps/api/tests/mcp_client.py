"""The official MCP client, talking HTTP to the real app inside the test process."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from starlette.types import ASGIApp

from tests.browser import Browser
from tests.helpers import call

# The two ways a client can open a connection: an opening handshake, or none since 2026-07-28.
ERAS = ("legacy", "auto")


@asynccontextmanager
async def assistant(app: ASGIApp, token: str, era: str = "legacy") -> AsyncIterator[Client]:
    http = httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app), headers={"Authorization": f"Bearer {token}"}
    )
    async with (
        http,
        Client(streamable_http_client("http://api.example/mcp", http_client=http), mode=era) as ai,
    ):
        yield ai


async def post(app: ASGIApp, method: str = "ping", **headers: str) -> tuple[int, Any, Browser]:
    """Send one raw message, to see what the client library would hide."""
    sender = Browser(app)
    given = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    given |= {name.replace("_", "-"): value for name, value in headers.items()}
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method}).encode()
    status, sender.headers, content = await call(app, "POST", "/mcp", given, body, sender.address)
    return status, json.loads(content) if content.startswith(b"{") else content, sender
