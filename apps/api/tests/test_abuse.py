"""What one visitor can use up, and who gets in without signing in."""

import asyncio
import re
from contextlib import AsyncExitStack
from uuid import uuid4

import pytest
from fastapi import FastAPI
from starlette.types import ASGIApp, Message

from tests.browser import SITE, with_app
from tests.helpers import call
from tests.test_cart_routes import menu
from tests.test_order_preview import customer
from tests.test_order_routes import ordered
from tests.test_order_stream import watching
from tests.test_token_routes import signed_in
from twiggy.services.rate_limit_service import TOKENS_PER_USER
from twiggy.transport.body_limit import LARGEST, LARGEST_CHAT
from twiggy.transport.sse.open_streams import MOST

# Everything a visitor without an account may ask for, and what protects it instead.
OPEN = {
    ("POST", "/api/v1/auth/signup"),  # Origin, and a limit per address
    ("POST", "/api/v1/auth/login"),  # the same
    ("GET", "/api/v1/groups/by-token/{share_token}"),  # the link itself
    ("POST", "/api/v1/groups/{group_id}/join"),  # the link itself
    ("GET", "/api/v1/status"),
    ("GET", "/health"),
}


@pytest.mark.usefixtures("app_login")
def test_every_other_route_needs_a_login(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        inner = getattr(app, "app", None)
        assert isinstance(inner, FastAPI)
        routes = [
            (method.upper(), path)
            for path, methods in inner.openapi()["paths"].items()
            for method in methods
        ]
        assert len(routes) > 35
        headers = {"Origin": SITE, "Content-Type": "application/json"}
        for method, path in routes:
            real = re.sub(r"\{\w+\}", str(uuid4()), path)
            status, _, _ = await call(app, method, real, headers, b"{}")
            assert (status in (401, 403)) != ((method, path) in OPEN), (method, path, status)

    with_app(monkeypatch, work)


@pytest.mark.parametrize(
    ("path", "limit"),
    [
        ("/api/v1/auth/login", LARGEST),
        ("/api/v1/voice/stt-fallback", LARGEST),
        ("/internal/agent/complete", LARGEST_CHAT),
    ],
)
def test_a_huge_request_is_not_read_to_its_end(
    monkeypatch: pytest.MonkeyPatch, path: str, limit: int
) -> None:
    chunk = b"a" * 100_000

    async def work(app: ASGIApp) -> None:
        read, sent = 0, []

        async def receive() -> Message:
            nonlocal read
            read += len(chunk)
            assert read <= limit + len(chunk)
            return {"type": "http.request", "body": chunk, "more_body": True}

        async def send(message: Message) -> None:
            sent.append(message)

        headers = [(b"origin", SITE.encode()), (b"content-type", b"application/json")]
        scope = {
            "type": "http",
            "method": "POST",
            "path": path,
            "query_string": b"",
            "client": ("192.0.2.1", 50000),
            "headers": headers,
        }
        await app(scope, receive, send)
        # Voice asks who it is first, and reads nothing at all.
        assert sent[0]["status"] == (401 if "voice" in path else 413)

    with_app(monkeypatch, work)


@pytest.mark.usefixtures("app_login")
def test_a_user_cannot_make_endless_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "many-tokens")
        for n in range(TOKENS_PER_USER.requests):
            assert (await me.send("POST", "/tokens", {"label": f"t{n}"}))[0] == 201
        status, body = await me.send("POST", "/tokens", {"label": "one more"})
        assert (status, body["error"]["code"]) == (429, "RATE_LIMIT")

    with_app(monkeypatch, work)


@pytest.mark.usefixtures("app_login")
def test_open_streams_are_limited_per_person(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(True, idli={})

    async def work(app: ASGIApp) -> None:
        me, _ = await customer(app)
        order = await ordered(me, ids["idli"])
        async with AsyncExitStack() as tabs:
            for _ in range(MOST):
                stream = await tabs.enter_async_context(watching(me, order))
                await stream.next()
            async with watching(me, order) as refused:
                assert refused.status == 429
            # Others are not affected.
            other, _ = await customer(app)
            theirs = await ordered(other, ids["idli"])
            async with watching(other, theirs) as stream:
                assert stream.status == 200
        # Closed tabs count no more.
        await asyncio.sleep(0.2)
        async with watching(me, order) as again:
            assert again.status == 200

    with_app(monkeypatch, work)
