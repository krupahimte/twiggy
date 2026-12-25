"""Calling the real app with an access token instead of the cookie."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import func, update
from starlette.types import ASGIApp

from tests.browser import Browser, with_app
from tests.catalog import dish, restaurant, store
from tests.test_token_routes import new_token, signed_in
from twiggy.db.models import Token, User
from twiggy.db.session import create_engine, create_session_factory

pytestmark = pytest.mark.usefixtures("app_login")


def bearer(token: str) -> str:
    return f"Bearer {token}"


async def set_last_used(token_id: str, at: datetime) -> None:
    engine = create_engine()
    async with create_session_factory(engine).begin() as session:
        await session.execute(
            update(Token).where(Token.id == UUID(token_id)).values(last_used_at=at)
        )
    await engine.dispose()


def test_token_identifies_its_owner_whatever_cookie_is_sent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def work(app: ASGIApp) -> None:
        alice, alice_id = await signed_in(app, "alice")
        bob, bob_id = await signed_in(app, "bob")
        token = (await new_token(alice))["token"]
        cookies = dict(bob.cookies)
        for client in (Browser(app), bob):
            for scheme in ("Bearer", "bearer"):
                status, body = await client.send("GET", "/me", Authorization=f"{scheme} {token}")
                assert (status, body["id"]) == (200, str(alice_id))
                assert "set-cookie" not in client.headers
        assert bob.cookies == cookies
        assert (await bob.send("GET", "/me"))[1]["id"] == str(bob_id)

    with_app(monkeypatch, work)


def test_tokens_that_do_not_work(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me, user_id = await signed_in(app, "broken")
        kept, revoked = await new_token(me, "kept"), await new_token(me, "revoked")
        assert (await me.send("GET", "/me", Authorization=bearer(revoked["token"])))[0] == 200
        assert (await me.send("DELETE", f"/tokens/{revoked['id']}"))[0] == 204
        invalid = ("", " ", "twg_", "twg_nope", kept["token"][4:], kept["token"] + "x", "\u00e9")
        status, error = await me.send("GET", "/me", Authorization="Bearer")
        assert (status, error["error"]["code"]) == (401, "AUTH_TOKEN_INVALID")
        # The valid cookie is sent each time, and must not help.
        for raw in invalid:
            status, error = await me.send("GET", "/me", Authorization=bearer(raw))
            assert (status, error["error"]["code"]) == (401, "AUTH_TOKEN_INVALID"), raw
            assert me.cookies
        status, error = await me.send("GET", "/me", Authorization=bearer(revoked["token"]))
        assert (status, error["error"]["code"]) == (401, "AUTH_TOKEN_REVOKED")

        assert (await me.send("GET", "/me", Authorization=bearer(kept["token"])))[0] == 200
        engine = create_engine()
        async with create_session_factory(engine).begin() as session:
            await session.execute(
                update(User).where(User.id == user_id).values(deleted_at=func.now())
            )
        await engine.dispose()
        status, error = await me.send("GET", "/me", Authorization=bearer(kept["token"]))
        assert (status, error["error"]["code"]) == (401, "AUTH_TOKEN_INVALID")

    with_app(monkeypatch, work)


def test_last_use_is_recorded_at_most_once_a_minute(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "used")
        token = await new_token(me)

        async def last_used() -> datetime | None:
            at = (await me.send("GET", "/tokens"))[1]["items"][0]["last_used_at"]
            return at and datetime.fromisoformat(at)

        async def use() -> None:
            assert (await me.send("GET", "/me", Authorization=bearer(token["token"])))[0] == 200

        assert await last_used() is None
        await use()
        first = await last_used()
        assert first is not None
        assert abs(datetime.now(UTC) - first) < timedelta(seconds=30)

        recent = datetime.now(UTC) - timedelta(seconds=30)
        await set_last_used(token["id"], recent)
        await use()
        assert await last_used() == recent

        await set_last_used(token["id"], datetime.now(UTC) - timedelta(seconds=61))
        await use()
        latest = await last_used()
        assert latest is not None
        assert latest > recent

    with_app(monkeypatch, work)


def test_each_token_has_its_own_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "busy")
        busy, idle = await new_token(me, "busy"), await new_token(me, "idle")

        async def use(token: str) -> tuple[int, Browser]:
            client = Browser(app)
            status, _ = await client.send("GET", "/me", Authorization=bearer(token))
            return status, client

        results = await asyncio.gather(*(use(busy["token"]) for _ in range(122)))
        assert sorted(status for status, _ in results) == [200] * 120 + [429] * 2
        for status, client in results:
            assert client.headers["X-RateLimit-Limit"] == "120"
            assert ("Retry-After" in client.headers) == (status == 429)
        status, client = await use(idle["token"])
        assert (status, client.headers["X-RateLimit-Remaining"]) == (200, "119")

        await me.send("GET", "/me")
        assert "X-RateLimit-Limit" not in me.headers

    with_app(monkeypatch, work)


def test_token_is_refused_while_redis_is_down(monkeypatch: pytest.MonkeyPatch) -> None:
    tokens: list[str] = []

    async def create(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "outage")
        tokens.append((await new_token(me))["token"])

    async def work(app: ASGIApp) -> None:
        status, error = await Browser(app).send("GET", "/me", Authorization=bearer(tokens[0]))
        assert (status, error["error"]["code"]) == (502, "UPSTREAM_REDIS_UNAVAILABLE")

    with_app(monkeypatch, create)
    # Nothing listens on port 1.
    with_app(monkeypatch, work, "redis://127.0.0.1:1/0")


def test_revoked_token_is_refused_on_every_route(monkeypatch: pytest.MonkeyPatch) -> None:
    place = restaurant("Open to tokens", "Goa")
    idli = dish(place["id"], "Idli")
    store([place], [idli])
    paths = (
        "/me",
        "/restaurants?city=Goa",
        f"/restaurants/{place['id']}",
        f"/restaurants/{place['id']}/menu",
        f"/dishes/{idli['id']}",
    )

    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "everywhere")
        lost, kept = await new_token(me, "lost"), await new_token(me, "kept")
        # Used everywhere first, so the menu is cached and must still not be served.
        for path in paths:
            tool = Browser(app)
            assert (await tool.send("GET", path, Authorization=bearer(lost["token"])))[0] == 200
        assert (await me.send("DELETE", f"/tokens/{lost['id']}"))[0] == 204
        for path in paths:
            tool = Browser(app)
            status, error = await tool.send("GET", path, Authorization=bearer(lost["token"]))
            assert (status, error["error"]["code"]) == (401, "AUTH_TOKEN_REVOKED"), path
            assert (await tool.send("GET", path, Authorization=bearer(kept["token"])))[0] == 200

    with_app(monkeypatch, work)


def test_reusing_a_label_does_not_revive_the_old_token(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "rotate")
        old = await new_token(me)
        assert (await me.send("DELETE", f"/tokens/{old['id']}"))[0] == 204
        new = await new_token(me)
        status, error = await Browser(app).send("GET", "/me", Authorization=bearer(old["token"]))
        assert (status, error["error"]["code"]) == (401, "AUTH_TOKEN_REVOKED")
        status, _ = await Browser(app).send("GET", "/me", Authorization=bearer(new["token"]))
        assert status == 200

    with_app(monkeypatch, work)


def test_signing_out_leaves_tokens_working(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me, user_id = await signed_in(app, "leaving")
        token = (await new_token(me))["token"]
        assert (await me.send("POST", "/auth/logout"))[0] == 204
        status, body = await Browser(app).send("GET", "/me", Authorization=bearer(token))
        assert (status, body["id"]) == (200, str(user_id))

    with_app(monkeypatch, work)
