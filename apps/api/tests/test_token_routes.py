"""Creating, listing, revoking and using access tokens through the real app."""

import asyncio
from hashlib import sha256
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from starlette.types import ASGIApp

from tests.browser import Browser, with_app
from twiggy.db.models import Token
from twiggy.db.session import create_engine, create_session_factory

pytestmark = pytest.mark.usefixtures("app_login")


async def signed_in(app: ASGIApp, name: str) -> tuple[Browser, UUID]:
    browser = Browser(app)
    body = {"email": f"{name}@x.in", "password": "Mango-lassi-42"}
    status, user = await browser.send("POST", "/auth/signup", body)
    assert status == 201
    return browser, UUID(user["id"])


async def new_token(browser: Browser, label: str = "laptop") -> dict[str, Any]:
    status, token = await browser.send("POST", "/tokens", {"label": label})
    assert status == 201
    assert isinstance(token, dict)
    return token


def test_token_is_shown_once_and_stored_as_a_hash(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me, user_id = await signed_in(app, "once")
        first = await new_token(me, " laptop ")
        assert first.keys() == {"id", "label", "token"}
        assert first["label"] == "laptop"
        assert first["token"].startswith("twg_")
        assert len(first["token"]) == 47
        second = await new_token(me, "phone")
        assert first["token"] != second["token"]

        status, listed = await me.send("GET", "/tokens")
        assert status == 200
        assert [item["label"] for item in listed["items"]] == ["phone", "laptop"]
        assert listed["items"][0].keys() == {"id", "label", "last_used_at", "created_at"}
        assert "twg_" not in str(listed)

        engine = create_engine()
        async with create_session_factory(engine).begin() as session:
            row = await session.scalar(select(Token).where(Token.id == UUID(first["id"])))
        await engine.dispose()
        assert row is not None
        assert row.user_id == user_id
        assert row.token_hash == sha256(first["token"].encode()).hexdigest()

    with_app(monkeypatch, work)


def test_label_is_unique_among_a_users_active_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "label")
        other, _ = await signed_in(app, "label-other")
        token = await new_token(me)
        status, error = await me.send("POST", "/tokens", {"label": "laptop"})
        assert (status, error["error"]["code"]) == (409, "TOKEN_LABEL_TAKEN")
        await new_token(other)

        assert await me.send("DELETE", f"/tokens/{token['id']}") == (204, None)
        await new_token(me)
        _, listed = await me.send("GET", "/tokens")
        assert len(listed["items"]) == 1

        results = await asyncio.gather(
            *(me.send("POST", "/tokens", {"label": "race"}) for _ in range(5))
        )
        assert sorted(status for status, _ in results) == [201, 409, 409, 409, 409]

    with_app(monkeypatch, work)


def test_other_users_tokens_look_like_missing_ones(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        alice, _ = await signed_in(app, "alice")
        bob, _ = await signed_in(app, "bob")
        token = await new_token(alice)
        assert (await bob.send("GET", "/tokens"))[1] == {"items": []}

        answers = []
        for token_id in (token["id"], uuid4()):
            status, error = await bob.send("DELETE", f"/tokens/{token_id}")
            assert status == 404
            answers.append((error["error"]["code"], error["error"]["message"]))
        assert answers[0] == answers[1]
        assert answers[0][0] == "NOT_FOUND"

        assert (await alice.send("DELETE", f"/tokens/{token['id']}"))[0] == 204
        assert (await alice.send("DELETE", f"/tokens/{token['id']}"))[0] == 404

    with_app(monkeypatch, work)


def test_managing_tokens_needs_the_cookie(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "manage")
        token = await new_token(me)
        requests = (
            ("GET", "/tokens", None),
            ("POST", "/tokens", {"label": "more"}),
            ("DELETE", f"/tokens/{token['id']}", None),
        )
        for method, path, body in requests:
            status, error = await Browser(app).send(method, path, body)
            assert (status, error["error"]["code"]) == (401, "AUTH_TOKEN_MISSING")
            # The cookie is sent as well, and must not help.
            bearer = f"Bearer {token['token']}"
            status, error = await me.send(method, path, body, Authorization=bearer)
            assert (status, error["error"]["code"]) == (403, "AUTH_NOT_PERMITTED")
        status, error = await me.send("POST", "/tokens", {"label": "x"}, X_CSRF_Token="wrong")
        assert (status, error["error"]["code"]) == (403, "AUTH_CSRF_MISMATCH")
        assert len((await me.send("GET", "/tokens"))[1]["items"]) == 1

    with_app(monkeypatch, work)


@pytest.mark.parametrize("label", ["", "   ", "x" * 121, "lap\0top", "lap\ud800top", 7])
def test_bad_labels_are_refused(monkeypatch: pytest.MonkeyPatch, label: object) -> None:
    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, f"bad-{uuid4().hex}")
        status, error = await me.send("POST", "/tokens", {"label": label})
        assert (status, error["error"]["code"]) == (422, "VALIDATION_OUT_OF_RANGE")

    with_app(monkeypatch, work)
