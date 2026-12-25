"""Showing an order before it is placed, through the real app."""

import asyncio
from collections.abc import Callable
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text, update
from starlette.types import ASGIApp

from tests.browser import Browser, with_app
from tests.helpers import open_redis
from tests.test_cart_routes import menu
from tests.test_cart_service import owner
from tests.test_guardrail_log import records
from tests.test_token_routes import signed_in
from twiggy.db.models import Confirmation, Dish, Profile, Restaurant
from twiggy.db.session import create_owner_engine

pytestmark = pytest.mark.usefixtures("app_login")

HOME = "12 Rose Lane, Pune"


async def customer(app: ASGIApp, **profile: Any) -> tuple[Browser, UUID]:
    """Sign up someone who is ready to order."""
    me, user_id = await signed_in(app, f"customer-{uuid4().hex}")
    wishes = {"city": "Pune", "diet": "nonveg", "allergens": [], "address": HOME} | profile
    wishes = {name: value for name, value in wishes.items() if value is not None}
    assert (await me.send("PATCH", "/me/profile", wishes))[0] == 200
    return me, user_id


async def fill(me: Browser, *dishes: str, quantity: int = 1) -> None:
    for dish_id in dishes:
        body = {"dish_id": dish_id, "quantity": quantity}
        assert (await me.send("POST", "/cart/items", body))[0] == 201


async def rows(statement: Any) -> list[Any]:
    """Read as the table owner."""
    engine = create_owner_engine()
    async with engine.connect() as conn:
        found = list(await conn.execute(statement))
    await engine.dispose()
    return found


def test_preview_shows_the_cart_and_leaves_it_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(
        idli={"price_paise": 5000, "prep_time_min": 10},
        vada={"price_paise": 7000, "prep_time_min": 25},
    )

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        await fill(me, ids["idli"], ids["vada"], quantity=2)
        cart = (await me.send("GET", "/cart"))[1]
        status, shown = await me.send("POST", "/orders/preview")
        assert status == 201
        assert shown == {
            "confirmation_id": shown["confirmation_id"],
            "expires_at": shown["expires_at"],
            "total_paise": 24000,
            "restaurant": {"id": ids["place"], "name": "Here"},
            "items": cart["items"],
            # The slowest dish, plus 5 km at 3 minutes each.
            "eta_minutes": 40,
            "requires_budget_confirm": False,
            "budget_cap_paise": 200_000,
        }
        assert (await me.send("GET", "/cart"))[1] == cart

        (row,) = await rows(select(Confirmation.__table__).where(Confirmation.user_id == user_id))
        assert (str(row.id), row.scope, row.consumed_at) == (shown["confirmation_id"], "solo", None)
        assert (row.expires_at - row.created_at).total_seconds() == 120
        assert HOME not in str(row.cart_snapshot)
        async with open_redis() as redis:
            assert 115 <= await redis.ttl(f"confirmation:{row.id}") <= 120

    with_app(monkeypatch, work)


def test_same_cart_same_confirmation(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={"price_paise": 5000}, vada={})

    async def work(app: ASGIApp) -> None:
        me, _ = await customer(app)
        await fill(me, ids["idli"])
        cart_id = (await me.send("GET", "/cart"))[1]["id"]
        answers = await asyncio.gather(
            *(me.send("POST", "/orders/preview", {"cart_id": cart_id}) for _ in range(4))
        )
        assert all(answer == answers[0] for answer in answers)
        first = answers[0][1]["confirmation_id"]

        # Redis forgot it. Asking again brings it back.
        async with open_redis() as redis:
            assert await redis.delete(f"confirmation:{first}") == 1
            assert (await me.send("POST", "/orders/preview"))[1]["confirmation_id"] == first
            assert await redis.exists(f"confirmation:{first}")

        seen = {first}
        await fill(me, ids["idli"])
        seen.add((await me.send("POST", "/orders/preview"))[1]["confirmation_id"])
        await owner(update(Dish).where(Dish.id == UUID(ids["idli"])).values(price_paise=5001))
        seen.add((await me.send("POST", "/orders/preview"))[1]["confirmation_id"])
        await owner(
            text(
                "UPDATE confirmations SET created_at = created_at - interval '3 minutes', "
                "expires_at = expires_at - interval '3 minutes'"
            )
        )
        seen.add((await me.send("POST", "/orders/preview"))[1]["confirmation_id"])
        assert len(seen) == 4

    with_app(monkeypatch, work)


def test_what_cannot_be_previewed(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        async def refused(who: Browser, body: object = None) -> tuple[int, str, dict[str, Any]]:
            status, answer = await who.send("POST", "/orders/preview", body)
            error = answer["error"]
            return status, error["code"], error["details"]

        me, _ = await customer(app)
        assert await refused(me) == (409, "CART_EMPTY", {})
        await me.send("GET", "/cart")
        assert await refused(me) == (409, "CART_EMPTY", {})

        other, _ = await customer(app)
        await fill(other, ids["idli"])
        theirs = {"cart_id": (await other.send("GET", "/cart"))[1]["id"]}
        assert await refused(me, theirs) == (404, "NOT_FOUND", {})

        homeless, _ = await customer(app, address=None)
        await fill(homeless, ids["idli"])
        status, code, details = await refused(homeless)
        assert (status, code) == (400, "VALIDATION_FIELD_REQUIRED")
        assert details["fields"][0]["field"] == "address"
        assert (await refused(Browser(app)))[:2] == (401, "AUTH_TOKEN_MISSING")

    with_app(monkeypatch, work)


@pytest.mark.parametrize(
    ("change", "status", "code"),
    [
        (lambda ids, me: update(Profile).where(Profile.user_id == me).values(allergens=["soy"]),
         422, "GUARDRAIL_ALLERGEN"),
        (lambda ids, me: update(Profile).where(Profile.user_id == me).values(diet="jain"),
         422, "GUARDRAIL_DIET"),
        (lambda ids, me: update(Restaurant).where(Restaurant.id == UUID(ids["place"]))
         .values(is_open=False), 409, "CART_RESTAURANT_CLOSED"),
        (lambda ids, me: update(Dish).where(Dish.id == UUID(ids["tofu"]))
         .values(is_available=False), 404, "NOT_FOUND"),
    ],
)  # fmt: skip
def test_whole_cart_is_checked_again(
    monkeypatch: pytest.MonkeyPatch,
    change: Callable[[dict[str, str], UUID], Any],
    status: int,
    code: str,
) -> None:
    # Only the last dish is a problem, so checking just the first would miss it.
    ids = menu(idli={"is_jain": True}, tofu={"allergens": ["soy"]})

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        await fill(me, ids["idli"], ids["tofu"])
        await owner(change(ids, user_id))
        got, answer = await me.send("POST", "/orders/preview")
        assert (got, answer["error"]["code"]) == (status, code)
        (record,) = await records(user_id)
        assert (record["tool"], record["payload"]["code"]) == ("preview_order", code)
        assert await rows(select(Confirmation.id).where(Confirmation.user_id == user_id)) == []

    with_app(monkeypatch, work)


def test_previews_are_limited_per_user(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me, _ = await customer(app)
        for _ in range(20):
            assert (await me.send("POST", "/orders/preview"))[0] == 409
        status, error = await me.send("POST", "/orders/preview")
        assert (status, error["error"]["code"]) == (429, "RATE_LIMIT")
        assert int(me.headers["Retry-After"]) >= 1
        other, _ = await customer(app)
        assert (await other.send("POST", "/orders/preview"))[0] == 409

    with_app(monkeypatch, work)
