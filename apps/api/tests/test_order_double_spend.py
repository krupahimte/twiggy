"""Attempts to get two orders out of one yes."""

import asyncio
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from starlette.types import ASGIApp

from tests.browser import Browser, with_app
from tests.helpers import holding, open_redis, queued
from tests.test_cart_routes import menu
from tests.test_cart_service import owner
from tests.test_order_place import orders_of, place, previewed, refused
from tests.test_order_preview import customer, fill
from tests.test_token_routes import new_token
from twiggy.db.models import Confirmation

pytestmark = pytest.mark.usefixtures("app_login")


async def twins(me: Browser, dish_id: str) -> tuple[str, str]:
    """Return two open confirmations for exactly the same cart."""
    await fill(me, dish_id)
    first = await previewed(me)
    (item,) = (await me.send("GET", "/cart"))[1]["items"]
    path = f"/cart/items/{item['id']}"
    assert (await me.send("PATCH", path, {"quantity": 2}))[0] == 200
    await previewed(me)
    assert (await me.send("PATCH", path, {"quantity": 1}))[0] == 200
    second = await previewed(me)
    assert first != second
    return first, second


def test_two_confirmations_for_one_cart_give_one_order(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        pair = await twins(me, ids["idli"])
        answers = await asyncio.gather(*(place(me, confirmation) for confirmation in pair * 2))
        assert sorted(status for status, _ in answers) == [201, 422, 422, 422]
        codes = sorted(answer["error"]["code"] for status, answer in answers if status == 422)
        assert codes == ["CONFIRMATION_CONSUMED", "CONFIRMATION_INVALID", "CONFIRMATION_INVALID"]
        assert await orders_of(user_id) == 1

        # The one that is left over does not buy the next cart, though it looks the same.
        await fill(me, ids["idli"])
        assert {await refused(me, confirmation) for confirmation in pair} == {
            (422, "CONFIRMATION_CONSUMED"),
            (422, "CONFIRMATION_INVALID"),
        }
        assert await orders_of(user_id) == 1

    with_app(monkeypatch, work)


def test_one_key_for_two_confirmations_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        pair, key = await twins(me, ids["idli"]), uuid4().hex
        answers = await asyncio.gather(*(place(me, confirmation, key) for confirmation in pair))
        assert sorted(status for status, _ in answers) == [201, 422]
        (error,) = [answer["error"] for status, answer in answers if status == 422]
        assert error["code"] == "VALIDATION_OUT_OF_RANGE"
        assert error["details"]["fields"][0]["field"] == "X-Idempotency-Key"
        assert await orders_of(user_id) == 1

    with_app(monkeypatch, work)


def test_a_refused_twin_does_not_free_the_key_of_an_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ids = menu(feast={"price_paise": 100_001})

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        await fill(me, ids["feast"], quantity=2)
        confirmation, key = await previewed(me), uuid4().hex
        row = select(Confirmation.id).where(Confirmation.id == UUID(confirmation))
        async with holding(row.with_for_update()) as conn:
            no = asyncio.create_task(place(me, confirmation, key))
            await queued(conn, 1)
            yes = asyncio.create_task(place(me, confirmation, key, budget_confirmed=True))
            await queued(conn, 2)
        first = await yes
        assert ((await no)[0], first[0]) == (422, 201)

        await fill(me, ids["feast"])
        second = await previewed(me)
        # Each refusal makes Redis forget the key again. The order still knows it.
        for _ in range(2):
            status, answer = await place(me, second, key)
            assert (status, answer["error"]["code"]) == (422, "VALIDATION_OUT_OF_RANGE")
            assert answer["error"]["details"]["fields"][0]["field"] == "X-Idempotency-Key"
        assert await place(me, confirmation, key, budget_confirmed=True) == first
        assert await orders_of(user_id) == 1

        # Keys are remembered for a day, wherever they are stored.
        async def age(interval: str) -> None:
            await owner(
                text(
                    f"UPDATE orders SET placed_at = placed_at - interval '{interval}' "
                    f"WHERE user_id = '{user_id}'"
                )
            )
            async with open_redis() as redis:
                async for name in redis.scan_iter(f"idempotency:{user_id}:*"):
                    await redis.delete(name)

        await age("23 hours 50 minutes")
        assert (await place(me, second, key))[0] == 422
        await age("10 minutes")
        assert (await place(me, second, key))[0] == 201

    with_app(monkeypatch, work)


@pytest.mark.parametrize("yes_first", [True, False])
def test_two_devices_in_line_for_one_confirmation(
    monkeypatch: pytest.MonkeyPatch, yes_first: bool
) -> None:
    """One device agrees to the large total and the other does not, in either order."""
    ids = menu(feast={"price_paise": 100_001})

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        bearer = f"Bearer {(await new_token(me))['token']}"
        await fill(me, ids["feast"], quantity=2)
        confirmation = await previewed(me)
        row = select(Confirmation.id).where(Confirmation.id == UUID(confirmation))
        async with holding(row.with_for_update()) as conn:
            first = asyncio.create_task(place(me, confirmation, budget_confirmed=yes_first))
            await queued(conn, 1)
            body = {"confirmation_id": confirmation, "budget_confirmed": not yes_first}
            second = asyncio.create_task(
                Browser(app).send(
                    "POST",
                    "/orders/place",
                    body,
                    Authorization=bearer,
                    X_Idempotency_Key=uuid4().hex,
                )
            )
            await queued(conn, 2)
        answers = [await first, await second]
        found = [answer["error"]["code"] if "error" in answer else code for code, answer in answers]
        # A no that came first does not use up the confirmation. A yes does.
        assert found == (
            [201, "CONFIRMATION_CONSUMED"] if yes_first else ["ORDER_BUDGET_NOT_CONFIRMED", 201]
        )
        assert await orders_of(user_id) == 1

    with_app(monkeypatch, work)


def test_cancelling_does_not_give_the_confirmation_back(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        await fill(me, ids["idli"])
        confirmation, key = await previewed(me), uuid4().hex
        first = await place(me, confirmation, key)
        assert (await me.send("POST", f"/orders/{first[1]['id']}/cancel"))[0] == 200
        assert await refused(me, confirmation) == (422, "CONFIRMATION_CONSUMED")
        assert await place(me, confirmation, key) == first
        assert await orders_of(user_id) == 1

    with_app(monkeypatch, work)


def test_someone_else_cannot_spend_it_at_the_same_time(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        thief, thief_id = await customer(app)
        await fill(me, ids["idli"])
        await fill(thief, ids["idli"])
        mine, key = await previewed(me), uuid4().hex
        # Even with the owner's key.
        answers = await asyncio.gather(
            place(thief, mine, key), place(me, mine, key), place(thief, mine, key)
        )
        assert [status for status, _ in answers] == [422, 201, 422]
        # Which of the two depends on whether the ticket was gone already.
        codes = {answers[n][1]["error"]["code"] for n in (0, 2)}
        assert codes <= {"CONFIRMATION_FOREIGN", "CONFIRMATION_INVALID"}
        assert (await orders_of(user_id), await orders_of(thief_id)) == (1, 0)

        # A key belongs to one user. Two people may pick the same one.
        await fill(me, ids["idli"])
        yes = [(who, await previewed(who)) for who in (me, thief)]
        same = uuid4().hex
        both = await asyncio.gather(*(place(who, shown, same) for who, shown in yes))
        assert [status for status, _ in both] == [201, 201]
        assert both[0][1]["id"] != both[1][1]["id"]

    with_app(monkeypatch, work)
