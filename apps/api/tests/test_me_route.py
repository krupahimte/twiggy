"""GET /me through the real app."""

from uuid import UUID

import pytest
from pydantic import SecretStr
from sqlalchemy import func, update
from starlette.types import ASGIApp

from tests.browser import Browser, with_app
from twiggy.db.models import Profile, User
from twiggy.db.session import create_engine, create_session_factory, user_session
from twiggy.repositories.profile_repo import ProfileRepo

pytestmark = pytest.mark.usefixtures("app_login")


async def signed_in(app: ASGIApp, name: str) -> tuple[Browser, UUID]:
    browser = Browser(app)
    body = {"email": f"{name}@x.in", "password": "Mango-lassi-42"}
    status, user = await browser.send("POST", "/auth/signup", body)
    assert status == 201
    return browser, UUID(user["id"])


def test_new_user_has_no_profile_and_the_cookies_are_renewed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def work(app: ASGIApp) -> None:
        me, user_id = await signed_in(app, "new")
        status, body = await me.send("GET", "/me")
        assert status == 200
        assert body == {
            "id": str(user_id),
            "email": "new@x.in",
            "profile": None,
            "created_at": body["created_at"],
        }
        renewed = me.headers.getlist("set-cookie")
        assert len(renewed) == 2
        assert all("Max-Age=604800" in cookie for cookie in renewed)

    with_app(monkeypatch, work)


def test_profile_is_the_users_own_and_hides_the_address(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        engine = create_engine()
        factory = create_session_factory(engine)
        alice, alice_id = await signed_in(app, "alice")
        bob, bob_id = await signed_in(app, "bob")
        async with user_session(factory, alice_id) as session:
            session.add(
                Profile(
                    user_id=alice_id,
                    city="pune",
                    diet="veg",
                    allergens=["peanut"],
                    address_enc=b"ciphertext",
                )
            )
        _, body = await alice.send("GET", "/me")
        assert body["profile"] == {
            "diet": "veg",
            "allergens": ["peanut"],
            "city": "pune",
            "default_budget_paise": 50000,
            "voice_enabled": True,
            "voice_choice": "default",
            "has_address": True,
        }
        _, body = await bob.send("GET", "/me")
        assert (body["id"], body["profile"]) == (str(bob_id), None)
        assert await ProfileRepo(factory, SecretStr("unused")).get(bob_id) is None
        await engine.dispose()

    with_app(monkeypatch, work)


def test_deleted_account_is_signed_out(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me, user_id = await signed_in(app, "gone")
        engine = create_engine()
        async with create_session_factory(engine).begin() as session:
            await session.execute(
                update(User).where(User.id == user_id).values(deleted_at=func.now())
            )
        await engine.dispose()
        status, error = await me.send("GET", "/me")
        assert (status, error["error"]["code"]) == (401, "AUTH_SESSION_EXPIRED")
        assert me.cookies == {}

    with_app(monkeypatch, work)


def test_signed_out_visitor_gets_a_401(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        status, error = await Browser(app).send("GET", "/me")
        assert (status, error["error"]["code"]) == (401, "AUTH_TOKEN_MISSING")

    with_app(monkeypatch, work)
