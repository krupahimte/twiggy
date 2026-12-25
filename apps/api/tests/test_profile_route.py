"""PATCH /me/profile through the real app."""

import asyncio
from uuid import UUID

import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import DBAPIError
from starlette.types import ASGIApp

from tests.browser import Browser, with_app
from tests.helpers import Factory, as_app
from tests.test_config import REQUIRED
from tests.test_token_routes import new_token, signed_in
from twiggy.db.models import Profile, User
from twiggy.db.session import user_session

pytestmark = pytest.mark.usefixtures("app_login")

PATH = "/me/profile"
FIRST: dict[str, object] = {"city": "pune", "diet": "veg", "allergens": ["peanut"]}
ADDRESS = "12 Baner Road, \u092a\u0941\u0923\u0947"


def test_first_save_creates_and_later_saves_change_only_what_is_sent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "first")
        expected = FIRST | {
            "default_budget_paise": 50000,
            "voice_enabled": True,
            "voice_choice": "default",
            "has_address": False,
        }
        assert await me.send("PATCH", PATH, FIRST) == (200, expected)

        steps: list[dict[str, object]] = [
            {"allergens": []},
            {"allergens": ["dairy", "egg"], "diet": "jain"},
            {"default_budget_paise": 0, "voice_enabled": False, "voice_choice": "female"},
            {},
            FIRST,
        ]
        for step in steps:
            expected |= step
            assert await me.send("PATCH", PATH, step) == (200, expected)
        assert (await me.send("GET", "/me"))[1]["profile"] == expected

    with_app(monkeypatch, work)


@pytest.mark.parametrize(
    ("body", "missing"),
    [
        ({}, ["city", "diet", "allergens"]),
        ({"city": "pune"}, ["diet", "allergens"]),
        ({"city": "pune", "diet": "veg", "address": ADDRESS}, ["allergens"]),
    ],
)
def test_first_save_must_say_what_the_user_can_eat(
    monkeypatch: pytest.MonkeyPatch, body: dict[str, object], missing: list[str]
) -> None:
    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, f"missing-{len(missing)}")
        status, error = await me.send("PATCH", PATH, body)
        assert (status, error["error"]["code"]) == (400, "VALIDATION_FIELD_REQUIRED")
        code = "VALIDATION_FIELD_REQUIRED"
        assert error["error"]["details"] == {
            "fields": [{"field": name, "code": code} for name in missing]
        }
        assert (await me.send("GET", "/me"))[1]["profile"] is None

    with_app(monkeypatch, work)


def test_address_is_encrypted_and_never_returned(monkeypatch: pytest.MonkeyPatch) -> None:
    owner: list[UUID] = []

    async def work(app: ASGIApp) -> None:
        me, user_id = await signed_in(app, "address")
        owner.append(user_id)
        for body in (FIRST | {"address": "old"}, {"address": ADDRESS}, {"city": "delhi"}):
            status, profile = await me.send("PATCH", PATH, body)
            assert status == 200
            assert profile["has_address"] is True
            assert "address" not in profile
        assert ADDRESS not in str(await me.send("GET", "/me"))

    async def stored(factory: Factory) -> tuple[bytes, str]:
        async with user_session(factory, owner[0]) as session:
            raw = await session.scalar(select(Profile.address_enc))
            key = REQUIRED["TWIGGY_FIELD_KEY"]
            plain = await session.scalar(select(func.pgp_sym_decrypt(Profile.address_enc, key)))
        assert raw is not None
        assert plain is not None
        return raw, plain

    async def wrong_key(factory: Factory) -> None:
        async with user_session(factory, owner[0]) as session:
            await session.scalar(select(func.pgp_sym_decrypt(Profile.address_enc, "wrong")))

    with_app(monkeypatch, work)
    raw, plain = as_app(stored)
    assert plain == ADDRESS
    assert ADDRESS.encode() not in raw
    # The fourth byte of the header names the cipher, and 9 is AES-256.
    assert raw[3] == 9
    with pytest.raises(DBAPIError):
        as_app(wrong_key)


def test_each_user_changes_only_their_own_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        alice, _ = await signed_in(app, "alice")
        bob, _ = await signed_in(app, "bob")
        await alice.send("PATCH", PATH, FIRST)
        before = (await alice.send("GET", "/me"))[1]
        # Bob has no profile, so an update that found Alice's would succeed.
        assert (await bob.send("PATCH", PATH, {"allergens": []}))[0] == 400
        assert (await bob.send("PATCH", PATH, FIRST | {"allergens": [], "city": "goa"}))[0] == 200
        assert (await bob.send("PATCH", PATH, {"diet": "nonveg"}))[0] == 200
        assert (await alice.send("GET", "/me"))[1] == before

    with_app(monkeypatch, work)


def test_two_first_saves_at_once_both_succeed(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "race")
        results = await asyncio.gather(*(me.send("PATCH", PATH, FIRST) for _ in range(5)))
        assert [status for status, _ in results] == [200] * 5

    with_app(monkeypatch, work)


def test_only_the_cookie_can_change_a_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "cookie")
        assert (await me.send("PATCH", PATH, FIRST))[0] == 200
        bearer = f"Bearer {(await new_token(me))['token']}"
        change: dict[str, list[str]] = {"allergens": []}
        attempts = (
            (await Browser(app).send("PATCH", PATH, change), 401, "AUTH_TOKEN_MISSING"),
            (await me.send("PATCH", PATH, change, Authorization=bearer), 403, "AUTH_NOT_PERMITTED"),
            (await me.send("PATCH", PATH, change, X_CSRF_Token="no"), 403, "AUTH_CSRF_MISMATCH"),
        )
        for (status, error), expected, code in attempts:
            assert (status, error["error"]["code"]) == (expected, code)
        # A token can still read it.
        _, body = await Browser(app).send("GET", "/me", Authorization=bearer)
        assert body["profile"]["allergens"] == ["peanut"]

    with_app(monkeypatch, work)


@pytest.mark.parametrize(
    "change",
    [
        {"address": None},
        {"address": "  "},
        {"address": "a\0b"},
        {"address": "x" * 2001},
        {"allergens": ["dust"]},
        {"default_budget_paise": -1},
        {"user_id": "01890a5d-ac96-774b-bcce-b302099a8057"},
        {"address_enc": "x"},
    ],
)
def test_bad_values_change_nothing(
    monkeypatch: pytest.MonkeyPatch, change: dict[str, object]
) -> None:
    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, f"bad-{abs(hash(str(change)))}")
        assert (await me.send("PATCH", PATH, FIRST))[0] == 200
        before = (await me.send("GET", "/me"))[1]
        assert (await me.send("PATCH", PATH, change | {"city": "goa"}))[0] == 422
        assert (await me.send("GET", "/me"))[1] == before

    with_app(monkeypatch, work)


def test_deleted_account_cannot_save(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me, user_id = await signed_in(app, "gone")

        async def delete(factory: Factory) -> None:
            async with factory.begin() as session:
                await session.execute(
                    update(User).where(User.id == user_id).values(deleted_at=text("now()"))
                )

        await asyncio.to_thread(as_app, delete)
        status, error = await me.send("PATCH", PATH, FIRST)
        assert (status, error["error"]["code"]) == (401, "AUTH_SESSION_EXPIRED")

    with_app(monkeypatch, work)
