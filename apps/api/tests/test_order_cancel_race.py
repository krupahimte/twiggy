"""Cancelling in the same moment as the kitchen or the courier takes the next step."""

import asyncio
import json
from datetime import timedelta
from typing import Any
from uuid import UUID

import pytest
from redis.asyncio import Redis
from sqlalchemy import select

from tests.browser import Browser
from tests.helpers import holding, queued
from tests.test_order_simulator import LIFE, turn, with_service
from tests.test_order_stream import watching
from twiggy.db.models import Order
from twiggy.repositories.order_schedule_repo import KEY

pytestmark = pytest.mark.usefixtures("app_login")


async def reach(orders: Any, user_id: UUID, order_id: str, status: str) -> None:
    for _ in range(LIFE.index(status)):
        await orders.advance(user_id, UUID(order_id), timedelta(0))


@pytest.mark.parametrize("cancel_first", [True, False])
@pytest.mark.parametrize("status", LIFE[:4])
def test_whoever_is_first_wins(
    monkeypatch: pytest.MonkeyPatch, status: str, cancel_first: bool
) -> None:
    async def work(me: Browser, user_id: UUID, order_id: str, orders: Any, redis: Redis) -> None:
        await reach(orders, user_id, order_id, status)
        row = select(Order.id).where(Order.id == UUID(order_id)).with_for_update()

        async def cancel() -> Any:
            return await me.send("POST", f"/orders/{order_id}/cancel")

        async def step() -> None:
            await turn(orders, redis, user_id, order_id)

        async with holding(row) as conn:
            tasks = []
            for number, act in enumerate((cancel, step) if cancel_first else (step, cancel), 1):
                tasks.append(asyncio.create_task(act()))
                await queued(conn, number)
        done = await asyncio.gather(*tasks)
        code, answer = done[0] if cancel_first else done[1]

        after = LIFE[: LIFE.index(status) + 2]
        # What the cancel finds when its turn comes, and not what was true when it was sent.
        met = status if cancel_first else after[-1]
        order = (await me.send("GET", f"/orders/{order_id}"))[1]
        timeline = [event["status"] for event in order["timeline"]]
        if met in ("PLACED", "ACCEPTED"):
            assert (code, answer["status"]) == (200, "CANCELLED")
            assert timeline == LIFE[: LIFE.index(met) + 1] + ["CANCELLED"]
            # A worker that was in the middle of its turn may have set the reminder once more.
            await turn(orders, redis, user_id, order_id)
            assert await redis.zscore(KEY, f"{user_id}:{order_id}") is None
            assert (await me.send("GET", f"/orders/{order_id}"))[1] == order
        else:
            assert (code, answer["error"]["code"]) == (409, "ORDER_NOT_CANCELLABLE")
            assert answer["error"]["details"] == {"status": met}
            assert timeline == after
            assert (order["cancelled_at"], order["cancel_reason"]) == (None, None)
        assert order["status"] == timeline[-1]
        times = [event["at"] for event in order["timeline"]]
        assert times == sorted(times)

    with_service(monkeypatch, work)


def test_watchers_never_see_a_cancel_that_came_too_late(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(me: Browser, user_id: UUID, order_id: str, orders: Any, redis: Redis) -> None:
        await reach(orders, user_id, order_id, "PREPARING")
        path = f"/orders/{order_id}/cancel"
        async with watching(me, order_id) as stream:
            answers = await asyncio.gather(
                me.send("POST", path, {"reason": "too slow"}),
                orders.advance(user_id, UUID(order_id), timedelta(0)),
                *(me.send("POST", path) for _ in range(3)),
            )
            assert [answers[n][0] for n in (0, 2, 3, 4)] == [409] * 4
            await orders.advance(user_id, UUID(order_id), timedelta(0))
            events = await stream.rest()
        assert [event["event"] for event in events] == ["status_changed"] * 4 + ["delivered"]
        assert [json.loads(event["data"])["status"] for event in events[:4]] == LIFE[:4]

    with_service(monkeypatch, work)
