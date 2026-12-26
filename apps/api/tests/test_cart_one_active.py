"""One person never has two carts, whatever their devices do at the same moment."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import select
from starlette.types import ASGIApp

from tests.browser import Browser, with_app
from tests.helpers import holding, queued
from tests.llm import paused_review
from tests.test_cart_routes import menu
from tests.test_order_place import orders_of, place, previewed
from tests.test_order_preview import customer, fill, rows
from tests.test_token_routes import new_token
from twiggy.db.models import Cart, CartItem, Dish

pytestmark = pytest.mark.usefixtures("app_login")


async def carts_of(user_id: UUID) -> dict[str, list[tuple[UUID, dict[str, int]]]]:
    """Return each cart's ID and dishes, by status."""
    found: dict[str, list[tuple[UUID, dict[str, int]]]] = {}
    for cart in await rows(select(Cart.id, Cart.status).where(Cart.user_id == user_id)):
        lines = await rows(
            select(Dish.name, CartItem.quantity)
            .join(Dish, Dish.id == CartItem.dish_id)
            .where(CartItem.cart_id == cart.id)
        )
        found.setdefault(cart.status, []).append((cart.id, {n: q for n, q in lines}))
    return found


def test_first_use_on_two_devices_makes_one_cart(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        bearer = f"Bearer {(await new_token(me))['token']}"
        body = {"dish_id": ids["idli"], "quantity": 1}
        assert await carts_of(user_id) == {}
        answers = await asyncio.gather(
            *(me.send("GET", "/cart") for _ in range(3)),
            *(
                Browser(app).send("POST", "/cart/items", body, Authorization=bearer)
                for _ in range(3)
            ),
        )
        assert [status for status, _ in answers] == [200] * 3 + [201] * 3
        (cart_id,) = {answer["id"] for _, answer in answers}
        assert await carts_of(user_id) == {"active": [(UUID(cart_id), {"idli": 3})]}

    with_app(monkeypatch, work)


def test_devices_with_different_carts_in_mind(monkeypatch: pytest.MonkeyPatch) -> None:
    """The laptop still shows the ordered cart. It can neither change it nor order it again."""
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        await fill(me, ids["idli"])
        old = (await me.send("GET", "/cart"))[1]
        assert (await place(me, await previewed(me)))[0] == 201
        path = f"/cart/items/{old['items'][0]['id']}"
        for method, body in (("PATCH", {"quantity": 9}), ("DELETE", None)):
            status, error = await me.send(method, path, body)
            assert (status, error["error"]["code"]) == (404, "CART_ITEM_NOT_FOUND")
        await fill(me, ids["idli"], quantity=2)
        status, error = await me.send("POST", "/orders/preview", {"cart_id": old["id"]})
        assert (status, error["error"]["code"]) == (404, "NOT_FOUND")
        carts = await carts_of(user_id)
        assert carts["ordered"] == [(UUID(old["id"]), {"idli": 1})]
        assert [dishes for _, dishes in carts["active"]] == [{"idli": 2}]

    with_app(monkeypatch, work)


@pytest.mark.parametrize("change", ["add", "clear"])
@pytest.mark.parametrize("order_first", [True, False])
def test_changing_the_cart_while_it_is_being_ordered(
    monkeypatch: pytest.MonkeyPatch, order_first: bool, change: str
) -> None:
    ids = menu(idli={}, vada={})
    reviewed, go_on = paused_review(monkeypatch)

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        await fill(me, ids["idli"])
        confirmation = await previewed(me)
        ((old, _),) = (await carts_of(user_id))["active"]

        # The order has passed its review and is about to be written.
        placing = asyncio.create_task(place(me, confirmation))
        await reviewed.wait()

        async def order() -> tuple[int, Any]:
            go_on.set()
            return await placing

        async def edit() -> tuple[int, Any]:
            if change == "clear":
                return await me.send("DELETE", "/cart")
            return await me.send("POST", "/cart/items", {"dish_id": ids["vada"], "quantity": 1})

        acts: list[Callable[[], Awaitable[tuple[int, Any]]]] = [order, edit]
        async with holding(select(Cart.id).where(Cart.id == old).with_for_update()) as conn:
            tasks = []
            for number, act in enumerate(acts if order_first else acts[::-1], 1):
                tasks.append(asyncio.ensure_future(act()))
                await queued(conn, number)
        done = await asyncio.gather(*tasks)
        ordered, edited = done if order_first else done[::-1]
        assert edited[0] == (201 if change == "add" else 204)

        carts = await carts_of(user_id)
        added = {"vada": 1} if change == "add" else {}
        ((active, dishes),) = carts["active"]
        if order_first:
            # What was agreed to is ordered, and the change went into a new cart.
            assert ordered[0] == 201
            assert [item["dish_name"] for item in ordered[1]["items"]] == ["idli"]
            assert carts["ordered"] == [(old, {"idli": 1})]
            assert (active == old, dishes) == (False, added)
        else:
            # Nobody agreed to the cart as it is now.
            assert (ordered[0], ordered[1]["error"]["code"]) == (422, "CONFIRMATION_INVALID")
            assert await orders_of(user_id) == 0
            assert (active, dishes) == (old, {"idli": 1} | added if change == "add" else {})

    with_app(monkeypatch, work)
