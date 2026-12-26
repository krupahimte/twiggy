"""Who gets through to the MCP endpoint, and how often."""

import asyncio

import pytest
from starlette.types import ASGIApp
from structlog.testing import capture_logs

from tests.browser import SITE, Browser, with_app
from tests.mcp_client import ERAS, assistant, post
from tests.test_bearer import bearer
from tests.test_token_routes import new_token, signed_in

pytestmark = pytest.mark.usefixtures("app_login")


@pytest.mark.parametrize("era", ERAS)
def test_a_token_opens_a_connection(monkeypatch: pytest.MonkeyPatch, era: str) -> None:
    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, f"mcp-{era}")
        async with assistant(app, (await new_token(me))["token"], era) as ai:
            assert ai.server_info is not None
            assert ai.server_info.name == "twiggy"
            assert (ai.protocol_version == "2026-07-28") == (era == "auto")
        assert (await me.send("GET", "/tokens"))[1]["items"][0]["last_used_at"]

    with_app(monkeypatch, work)


def test_nothing_else_does(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "mcp-refused")
        cookies = "; ".join(f"{k}={v}" for k, v in me.cookies.items())
        status, answer, sender = await post(app, Cookie=cookies)
        assert (status, answer["error"]["code"]) == (401, "AUTH_TOKEN_MISSING")
        assert answer["error"]["request_id"] == sender.headers["X-Request-ID"]
        status, answer, _ = await post(app, Authorization=bearer("twg_nope"))
        assert (status, answer["error"]["code"]) == (401, "AUTH_TOKEN_INVALID")

        # Checked on every message, so there is no session that outlives the token.
        token = await new_token(me)
        assert (await post(app, Authorization=bearer(token["token"])))[0] == 200
        assert (await me.send("DELETE", f"/tokens/{token['id']}"))[0] == 204
        status, answer, _ = await post(app, Authorization=bearer(token["token"]))
        assert (status, answer["error"]["code"]) == (401, "AUTH_TOKEN_REVOKED")

    with_app(monkeypatch, work)


def test_other_websites_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "mcp-origin")
        token = bearer((await new_token(me))["token"])
        assert (await post(app, Authorization=token, Origin=SITE))[0] == 200
        assert (await post(app, Authorization=token, Origin="https://evil.example"))[0] == 403

    with_app(monkeypatch, work)


def test_sixty_messages_a_minute_per_token(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "mcp-busy")
        busy = bearer((await new_token(me, "busy"))["token"])
        idle = bearer((await new_token(me, "idle"))["token"])
        first = (await post(app, Authorization=busy))[2].headers
        assert (first["X-RateLimit-Limit"], first["X-RateLimit-Remaining"]) == ("60", "59")
        sent = await asyncio.gather(*(post(app, Authorization=busy) for _ in range(59)))
        assert {status for status, _, _ in sent} == {200}

        status, answer, sender = await post(app, Authorization=busy)
        assert (status, answer["error"]["code"]) == (429, "RATE_LIMIT")
        assert 1 <= int(sender.headers["Retry-After"]) <= 60
        assert (await post(app, Authorization=idle))[0] == 200
        # REST has its own count.
        assert (await Browser(app).send("GET", "/me", Authorization=busy))[0] == 200

    with_app(monkeypatch, work)


def test_logs_name_the_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "mcp-logged")
        token = bearer((await new_token(me))["token"])
        with capture_logs() as logs:
            for given in (token, bearer("twg_nope")):
                await post(app, Authorization=given)
        requests = [entry for entry in logs if entry["event"] == "request"]
        assert [(entry["route"], entry["status"]) for entry in requests] == [
            ("/mcp", 200),
            ("/mcp", 401),
        ]

    with_app(monkeypatch, work)
