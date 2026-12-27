"""Placing an order exactly once, through the real app."""

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, text, update
from starlette.types import ASGIApp

from tests.browser import Browser, with_app
from tests.helpers import open_redis
from tests.test_cart_routes import menu
from tests.test_cart_service import owner
from tests.test_guardrail_log import records
from tests.test_order_preview import HOME, customer, fill, rows
from twiggy.db.models import Cart, Confirmation, Dish, Order, OrderItem, Profile, Restaurant
from twiggy.domain.errors import (
    ConfirmationConsumedError,
    ConfirmationExpiredError,
    ConfirmationInvalidError,
    ConfirmationScopeError,
    RedisUnavailableError,
    TwiggyError,
)
from twiggy.domain.order import LockedConfirmation, Ticket
from twiggy.repositories.confirmation_ticket_repo import ConfirmationTicketRepo
from twiggy.repositories.idempotency_repo import IdempotencyRepo
from twiggy.services.confirmation_service import ConfirmationService
from twiggy_schemas import entities
from twiggy_schemas.enums import ConfirmationScope

pytestmark = pytest.mark.usefixtures("app_login")


async def previewed(me: Browser) -> str:
    status, shown = await me.send("POST", "/orders/preview")
    assert status == 201
    return str(shown["confirmation_id"])


async def place(
    me: Browser, confirmation_id: str, key: str | None = None, **more: Any
) -> tuple[int, Any]:
    body = {"confirmation_id": confirmation_id} | more
    return await me.send("POST", "/orders/place", body, X_Idempotency_Key=key or uuid4().hex)


async def refused(me: Browser, confirmation_id: str, **more: Any) -> tuple[int, str]:
    status, answer = await place(me, confirmation_id, **more)
    return status, answer["error"]["code"]


async def orders_of(user_id: UUID) -> int:
    (found,) = await rows(select(func.count()).where(Order.user_id == user_id))
    return int(found[0])


def test_order_is_a_copy_of_what_was_agreed(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={"price_paise": 5000}, vada={"price_paise": 7000})

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        await fill(me, ids["idli"], ids["vada"], quantity=2)
        cart = (await me.send("GET", "/cart"))[1]
        confirmation = await previewed(me)
        status, order = await place(me, confirmation)
        assert status == 201
        assert order["status"] == "PLACED"
        assert [event["status"] for event in order["timeline"]] == ["PLACED"]
        assert (order["total_paise"], order["delivery_address"]) == (24000, HOME)
        assert (order["restaurant"]["id"], order["source"]) == (ids["place"], "solo")
        assert {item["quantity"] for item in order["items"]} == {2}
        assert {i["dish_name"]: i["price_paise_at_order"] for i in order["items"]} == {
            "idli": 5000,
            "vada": 7000,
        }

        # The ordered cart is closed, and the next one is empty.
        after = (await me.send("GET", "/cart"))[1]
        assert (after["items"], after["id"] == cart["id"]) == ([], False)
        assert await rows(select(Cart.status).where(Cart.id == UUID(cart["id"]))) == [("ordered",)]
        (row,) = await rows(
            select(Confirmation.consumed_at).where(Confirmation.id == UUID(confirmation))
        )
        assert row.consumed_at

        await owner(
            update(Dish).where(Dish.id == UUID(ids["idli"])).values(name="rava", price_paise=9)
        )
        stored = await rows(
            select(OrderItem.dish_name, OrderItem.price_paise_at_order)
            .join(Order, Order.id == OrderItem.order_id)
            .where(Order.user_id == user_id)
        )
        assert set(stored) == {("idli", 5000), ("vada", 7000)}
        (kept,) = await rows(select(Order.delivery_address_enc).where(Order.user_id == user_id))
        assert HOME.encode() not in kept.delivery_address_enc

    with_app(monkeypatch, work)


def test_same_key_at_once_gives_one_order_and_one_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        await fill(me, ids["idli"])
        confirmation, key = await previewed(me), uuid4().hex
        answers = await asyncio.gather(*(place(me, confirmation, key) for _ in range(5)))
        assert [status for status, _ in answers] == [201] * 5
        assert all(answer == answers[0] for answer in answers)
        assert await orders_of(user_id) == 1

    with_app(monkeypatch, work)


def test_different_keys_at_once_give_one_order(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        await fill(me, ids["idli"])
        confirmation = await previewed(me)
        answers = await asyncio.gather(*(place(me, confirmation) for _ in range(5)))
        assert sorted(status for status, _ in answers) == [201, 422, 422, 422, 422]
        codes = {answer["error"]["code"] for status, answer in answers if status == 422}
        assert codes == {"CONFIRMATION_CONSUMED"}
        assert await orders_of(user_id) == 1

    with_app(monkeypatch, work)


def test_repeat_gets_the_original_answer_even_without_redis_memory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        await fill(me, ids["idli"])
        confirmation, key = await previewed(me), uuid4().hex
        first = await place(me, confirmation, key)
        # The order moved on, and Redis lost everything it knew about this request.
        await owner(
            text(
                "WITH moved AS (UPDATE orders SET status = 'CANCELLED', cancelled_at = now(), "
                f"cancel_reason = 'x' WHERE user_id = '{user_id}' RETURNING id) "
                "INSERT INTO order_events (order_id, status) SELECT id, 'CANCELLED' FROM moved"
            )
        )
        async with open_redis() as redis:
            keys = [name async for name in redis.scan_iter(f"idempotency:{user_id}:*")]
            assert len(keys) == 1
            assert key not in keys[0]
            assert 86_300 < await redis.ttl(keys[0]) <= 86_400
            await redis.delete(*keys)
        assert await place(me, confirmation, key) == first
        assert await orders_of(user_id) == 1

        # The key belongs to that order. Using it for another one is a mistake, not a repeat.
        await fill(me, ids["idli"])
        second = await previewed(me)
        status, error = await place(me, second, key)
        assert (status, error["error"]["code"]) == (422, "VALIDATION_OUT_OF_RANGE")
        assert error["error"]["details"]["fields"][0]["field"] == "X-Idempotency-Key"
        assert (await place(me, second))[0] == 201

    with_app(monkeypatch, work)


def test_large_order_needs_a_second_yes(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(feast={"price_paise": 100_000}, water={"price_paise": 1})

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        await fill(me, ids["feast"], quantity=2)
        assert (await place(me, await previewed(me)))[0] == 201
        await fill(me, ids["feast"], quantity=2)
        await fill(me, ids["water"])
        status, shown = await me.send("POST", "/orders/preview")
        assert (shown["total_paise"], shown["requires_budget_confirm"]) == (200_001, True)
        confirmation, key = shown["confirmation_id"], uuid4().hex
        status, error = await place(me, confirmation, key)
        assert (status, error["error"]["code"]) == (422, "ORDER_BUDGET_NOT_CONFIRMED")
        assert error["error"]["details"] == {"total_paise": 200_001, "budget_cap_paise": 200_000}
        (record,) = await records(user_id)
        assert (record["tool"], record["violation_type"]) == ("place_order", "budget")
        # A refusal leaves the preview, the cart and the key usable.
        assert len((await me.send("GET", "/cart"))[1]["items"]) == 2
        assert (await place(me, confirmation, key, budget_confirmed=True))[0] == 201

    with_app(monkeypatch, work)


def test_confirmations_that_are_no_good(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        other, other_id = await customer(app)
        await fill(me, ids["idli"])
        await fill(other, ids["idli"])
        mine = await previewed(me)
        assert await refused(other, mine) == (422, "CONFIRMATION_FOREIGN")
        assert await refused(me, str(uuid4())) == (422, "CONFIRMATION_INVALID")

        async with open_redis() as redis:
            ticket = await redis.get(f"confirmation:{mine}")
            assert ticket
            await redis.delete(f"confirmation:{mine}")
            assert await refused(me, mine) == (410, "CONFIRMATION_EXPIRED")
            # Too old in Postgres, although Redis still has it.
            await redis.set(f"confirmation:{mine}", ticket)
        await owner(
            text(
                "UPDATE confirmations SET created_at = created_at - interval '3 minutes', "
                f"expires_at = expires_at - interval '3 minutes' WHERE id = '{mine}'"
            )
        )
        assert await refused(me, mine) == (410, "CONFIRMATION_EXPIRED")
        assert (await orders_of(user_id), await orders_of(other_id)) == (0, 0)
        assert len((await me.send("GET", "/cart"))[1]["items"]) == 1

    with_app(monkeypatch, work)


def test_cart_changed_after_the_preview(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={"price_paise": 5000}, vada={})

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        await fill(me, ids["idli"])
        first = await previewed(me)
        await fill(me, ids["vada"])
        assert await refused(me, first) == (422, "CONFIRMATION_INVALID")
        second = await previewed(me)
        await owner(update(Dish).where(Dish.id == UUID(ids["idli"])).values(price_paise=5001))
        assert await refused(me, second) == (422, "CONFIRMATION_INVALID")
        third, key = await previewed(me), uuid4().hex
        assert (await me.send("DELETE", "/cart"))[0] == 204
        assert (await place(me, third, key))[0] == 422
        assert await orders_of(user_id) == 0
        # Nothing was ordered with that key, so the next preview may use it.
        await fill(me, ids["idli"])
        assert (await place(me, await previewed(me), key))[0] == 201

    with_app(monkeypatch, work)


@pytest.mark.parametrize(
    ("model", "change", "status", "code"),
    [
        (Restaurant, {"is_open": False}, 409, "ORDER_RESTAURANT_CLOSED"),
        (Dish, {"allergens": ["soy"]}, 422, "GUARDRAIL_ALLERGEN"),
        (Dish, {"is_available": False}, 404, "NOT_FOUND"),
        (Profile, {"diet": "jain"}, 422, "GUARDRAIL_DIET"),
        (Profile, {"address_enc": None}, 400, "VALIDATION_FIELD_REQUIRED"),
    ],
)
def test_everything_is_checked_again_when_placing(
    monkeypatch: pytest.MonkeyPatch, model: Any, change: dict[str, Any], status: int, code: str
) -> None:
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app, allergens=["soy"])
        await fill(me, ids["idli"])
        confirmation = await previewed(me)
        which = {
            Restaurant: Restaurant.id == UUID(ids["place"]),
            Dish: Dish.id == UUID(ids["idli"]),
            Profile: Profile.user_id == user_id,
        }
        await owner(update(model).where(which[model]).values(**change))
        assert await refused(me, confirmation) == (status, code)
        assert await orders_of(user_id) == 0
        logged = [record["payload"]["code"] for record in await records(user_id)]
        assert logged == ([] if model is Profile and status == 400 else [code])
        assert len((await me.send("GET", "/cart"))[1]["items"]) == 1

    with_app(monkeypatch, work)


def test_the_key_is_required(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me, _ = await customer(app)
        body = {"confirmation_id": str(uuid4())}
        status, error = await me.send("POST", "/orders/place", body)
        assert (status, error["error"]["code"]) == (400, "VALIDATION_FIELD_REQUIRED")
        assert error["error"]["details"]["fields"][0]["field"] == "X-Idempotency-Key"
        for key in ("", "x" * 256):
            status, _ = await me.send("POST", "/orders/place", body, X_Idempotency_Key=key)
            assert status == 422
        for _ in range(10):
            assert (await place(me, str(uuid4())))[0] == 422
        assert (await place(me, str(uuid4())))[0] == 429

    with_app(monkeypatch, work)


def test_redis_failing_after_the_order_does_not_hide_it(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={})

    async def broken(self: object, confirmation_id: UUID) -> None:
        raise RedisUnavailableError

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        await fill(me, ids["idli"])
        confirmation, key = await previewed(me), uuid4().hex
        monkeypatch.setattr(ConfirmationTicketRepo, "drop", broken)
        first = await place(me, confirmation, key)
        assert first[0] == 201
        assert await place(me, confirmation, key) == first
        assert await refused(me, confirmation) == (422, "CONFIRMATION_CONSUMED")
        assert await orders_of(user_id) == 1

    with_app(monkeypatch, work)


def test_redis_failing_after_a_refusal_does_not_hide_it(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={"price_paise": 200_001})

    async def broken(self: object, user_id: UUID, key: str) -> None:
        raise RedisUnavailableError

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        await fill(me, ids["idli"])
        confirmation, key = await previewed(me), uuid4().hex
        monkeypatch.setattr(IdempotencyRepo, "release", broken)
        status, answer = await place(me, confirmation, key)
        assert (status, answer["error"]["code"]) == (422, "ORDER_BUDGET_NOT_CONFIRMED")
        assert (await place(me, confirmation, key, budget_confirmed=True))[0] == 201
        assert await orders_of(user_id) == 1

    with_app(monkeypatch, work)


NOW = datetime.now(UTC)


@pytest.mark.parametrize(
    ("changes", "expired", "ticket", "error"),
    [
        ({}, True, True, ConfirmationExpiredError),
        ({}, False, False, ConfirmationExpiredError),
        ({"consumed_at": NOW}, True, False, ConfirmationConsumedError),
        ({"scope": "group", "group_id": uuid4()}, False, True, ConfirmationScopeError),
        (None, False, False, ConfirmationInvalidError),
    ],
)
def test_redeeming(
    changes: dict[str, Any] | None, expired: bool, ticket: bool, error: type[TwiggyError]
) -> None:
    user_id = uuid4()
    found = None
    if changes is not None:
        base = {
            "id": uuid4(),
            "user_id": user_id,
            "scope": "solo",
            "cart_snapshot": {},
            "group_id": None,
            "expires_at": NOW + timedelta(seconds=9),
            "consumed_at": None,
            "created_at": NOW,
        }
        found = LockedConfirmation(entities.Confirmation.model_validate(base | changes), expired)
    held = Ticket(user_id=user_id, scope=ConfirmationScope.SOLO) if ticket else None
    # Deciding needs none of the service's parts.
    service = ConfirmationService(None, None, None)  # type: ignore[arg-type]
    with pytest.raises(error):
        service.redeem(found, held)
