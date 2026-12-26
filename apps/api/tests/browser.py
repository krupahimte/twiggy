"""A minimal browser for the real app: keeps cookies and sends the CSRF token."""

import asyncio
import json
import secrets
from collections.abc import Awaitable, Callable
from http.cookies import SimpleCookie
from ipaddress import IPv4Address
from typing import Any

import pytest
from fastapi import FastAPI
from starlette.datastructures import Headers
from starlette.types import ASGIApp

from tests.helpers import REDIS_URL, call
from tests.llm import FakeProviders
from tests.test_config import REQUIRED
from twiggy.main import create_app

SITE = "https://a.example"


class Browser:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.cookies: dict[str, str] = {}
        self.headers = Headers()
        # Its own address, so browsers do not use up each other's rate limit.
        self.address = str(IPv4Address(0x0A000000 + secrets.randbits(24)))

    async def send(
        self, method: str, path: str, body: object = None, **headers: str
    ) -> tuple[int, Any]:
        """Send a request and return the status and the decoded body."""
        given = {"Origin": SITE, "Content-Type": "application/json"}
        if self.cookies:
            given["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
            given["X-CSRF-Token"] = self.cookies.get("twg_csrf", "")
        given |= {name.replace("_", "-"): value for name, value in headers.items()}
        raw = b"" if body is None else json.dumps(body).encode()
        status, self.headers, content = await call(
            self.app, method, f"/api/v1{path}", given, raw, self.address
        )
        for cookie in self.headers.getlist("set-cookie"):
            for name, morsel in SimpleCookie(cookie).items():
                self.cookies.pop(name, None)
                if morsel["max-age"] != "0":
                    self.cookies[name] = morsel.value
        return status, json.loads(content) if content else None


def with_app[T](
    patch: pytest.MonkeyPatch,
    work: Callable[[ASGIApp], Awaitable[T]],
    redis_url: str = REDIS_URL,
    providers: FakeProviders | None = None,
) -> T:
    """Run `work` against the app as `create_app` builds it, but never call a real model."""
    patch.setattr("twiggy.main.create_http", (providers or FakeProviders()).client)
    # All tests share one count for the day.
    for name in (
        "RATE_LIMIT_GEMINI_RPM",
        "RATE_LIMIT_GROQ_RPM",
        "DAILY_CAP_GEMINI",
        "DAILY_CAP_EMBEDDING",
    ):
        patch.setenv(f"LLM_{name}", "1000000")
    patch.setenv("VOICE_DAILY_CAP_STT", "1000000")
    for name, value in REQUIRED.items():
        if name != "DATABASE_URL":
            patch.setenv(name, value)
    patch.setenv("REDIS_URL", redis_url)
    # Both are set once per process and belong to other tests.
    patch.setattr("twiggy.main.configure_logging", lambda level: None)
    patch.setattr("twiggy.main.trace.set_tracer_provider", lambda provider: None)

    async def go() -> T:
        app = create_app()
        assert isinstance(app.app, FastAPI)
        async with app.app.router.lifespan_context(app.app):
            return await work(app)

    return asyncio.run(go())
