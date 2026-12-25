"""Orders move by themselves, one step at a time, whatever happens to Redis or the worker."""

import asyncio
from collections.abc import Awaitable, Callable, Iterator
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
import structlog
from redis.asyncio import Redis
from starlette.types import ASGIApp

from tests.browser import Browser, with_app
from tests.helpers import open_redis
from tests.test_cart_routes import menu
from tests.test_order_preview import customer
from tests.test_order_routes import ordered
from twiggy.domain.errors import RedisUnavailableError
from twiggy.repositories.order_channel_repo import OrderChannelRepo
from twiggy.repositories.order_schedule_repo import KEY, Claim, OrderScheduleRepo
from twiggy.workers.order_simulator import OrderSimulator

pytestmark = pytest.mark.usefixtures("app_login")

LIFE = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
STEP = 0.3


@pytest.fixture
def fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ORDER_STEP_SECONDS", str(STEP))


async def finished(me: Browser, order_id: str, status: str = "DELIVERED") -> Any:
    async with asyncio.timeout(20):
        while True:
            order = (await me.send("GET", f"/orders/{order_id}"))[1]
            if order["status"] == status:
                return order
            await asyncio.sleep(0.05)


@pytest.mark.usefixtures("fast")
def test_order_is_delivered_step_by_step(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        order_id = await ordered(me, ids["idli"])
        order = await finished(me, order_id)
        assert [event["status"] for event in order["timeline"]] == LIFE
        times = [event["at"] for event in order["timeline"]]
        assert times == sorted(times)
        assert (order["placed_at"], order["accepted_at"], order["delivered_at"]) == (
            times[0],
            times[1],
            times[4],
        )
        async with open_redis() as redis:
            await asyncio.sleep(0.2)
            assert await redis.zscore(KEY, f"{user_id}:{order_id}") is None

    with_app(monkeypatch, work)


@pytest.mark.usefixtures("fast")
def test_cancelled_order_stays_cancelled(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, _ = await customer(app)
        order_id = await ordered(me, ids["idli"])
        assert (await me.send("POST", f"/orders/{order_id}/cancel"))[0] == 200
        await asyncio.sleep(STEP * 4)
        order = (await me.send("GET", f"/orders/{order_id}"))[1]
        assert [event["status"] for event in order["timeline"]] == ["PLACED", "CANCELLED"]

    with_app(monkeypatch, work)


@pytest.mark.usefixtures("fast")
def test_lost_reminder_comes_back_when_the_order_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        order_id = await ordered(me, ids["idli"])
        async with open_redis() as redis:
            assert await redis.zrem(KEY, f"{user_id}:{order_id}") == 1
        await finished(me, order_id)

    with_app(monkeypatch, work)


def with_service(
    monkeypatch: pytest.MonkeyPatch,
    work: Callable[[Browser, UUID, str, Any, Redis], Awaitable[None]],
) -> None:
    """Order something in an app whose own worker stands still."""
    ids = menu(idli={})

    async def idle(self: object) -> None:
        await asyncio.Event().wait()

    monkeypatch.setattr(OrderSimulator, "run", idle)

    async def go(app: Any) -> None:
        me, user_id = await customer(app)
        order_id = await ordered(me, ids["idli"])
        async with open_redis() as redis:
            await work(me, user_id, order_id, app.app.state.order_service, redis)

    with_app(monkeypatch, go)


def test_two_workers_at_once_take_one_step(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(me: Browser, user_id: UUID, order_id: str, orders: Any, redis: Redis) -> None:
        order, step = UUID(order_id), timedelta(seconds=1)
        early = await orders.advance(user_id, order, step)
        assert timedelta(0) < early <= step
        await asyncio.sleep(1)
        waits = await asyncio.gather(*(orders.advance(user_id, order, step) for _ in range(5)))
        assert sum(wait == step for wait in waits) == 1
        timeline = (await me.send("GET", f"/orders/{order_id}"))[1]["timeline"]
        assert [event["status"] for event in timeline] == ["PLACED", "ACCEPTED"]
        # Neither another user nor an unknown order has anything to move.
        assert await orders.advance(uuid4(), order, timedelta(0)) is None
        assert await orders.advance(user_id, uuid4(), timedelta(0)) is None

    with_service(monkeypatch, work)


def test_step_and_cancel_at_once_keep_the_timeline_in_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def work(me: Browser, user_id: UUID, order_id: str, orders: Any, redis: Redis) -> None:
        order = UUID(order_id)
        await asyncio.gather(
            *(orders.advance(user_id, order, timedelta(0)) for _ in range(3)),
            me.send("POST", f"/orders/{order_id}/cancel"),
            return_exceptions=True,
        )
        found = (await me.send("GET", f"/orders/{order_id}"))[1]
        steps = [event["status"] for event in found["timeline"]]
        assert found["status"] == steps[-1]
        if "CANCELLED" in steps:
            assert steps in (["PLACED", "CANCELLED"], ["PLACED", "ACCEPTED", "CANCELLED"])
        else:
            assert steps == LIFE[:4]

    with_service(monkeypatch, work)


def test_change_stands_when_it_cannot_be_announced(monkeypatch: pytest.MonkeyPatch) -> None:
    async def broken(self: object, *args: object) -> None:
        raise RedisUnavailableError

    async def work(me: Browser, user_id: UUID, order_id: str, orders: Any, redis: Redis) -> None:
        monkeypatch.setattr(OrderChannelRepo, "publish", broken)
        with structlog.testing.capture_logs() as lines:
            assert await orders.advance(user_id, UUID(order_id), timedelta(0)) is not None
        assert [line["event"] for line in lines] == ["order_redis_step_failed"]
        assert (await me.send("GET", f"/orders/{order_id}"))[1]["status"] == "ACCEPTED"

    with_service(monkeypatch, work)


def test_one_bad_order_or_an_outage_does_not_stop_the_worker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    good, bad = (uuid4(), uuid4()), (uuid4(), uuid4())
    moved = []

    class Orders:
        async def advance(self, user_id: UUID, order_id: UUID, step: timedelta) -> None:
            if (user_id, order_id) == bad:
                raise LookupError
            moved.append(order_id)

    async def go() -> None:
        async with open_redis() as redis:
            await redis.delete(KEY)
            schedule = OrderScheduleRepo(redis)
            for pair in (bad, good):
                await schedule.add(*pair, timedelta(0))
            await asyncio.sleep(0.01)
            worker = OrderSimulator(Orders(), schedule, timedelta(seconds=9))  # type: ignore[arg-type]
            with structlog.testing.capture_logs() as lines:
                await worker.tick()
            assert moved == [good[1]]
            assert [line["event"] for line in lines] == ["order_step_failed"]
            # The bad one is kept for another try, later.
            assert await redis.zcard(KEY) == 1
            claim = await schedule.claim()
            assert claim.due == []
            assert claim.next and claim.next > timedelta(seconds=25)
            await redis.delete(KEY)

            pauses = []
            answers: Iterator[Exception | timedelta] = iter(
                [RedisUnavailableError(), LookupError(), timedelta(seconds=7)]
            )

            async def tick(self: object) -> timedelta:
                answer = next(answers)
                if isinstance(answer, Exception):
                    raise answer
                return answer

            async def sleep(seconds: float) -> None:
                pauses.append(seconds)
                if len(pauses) == 3:
                    raise asyncio.CancelledError

            monkeypatch.setattr(OrderSimulator, "tick", tick)
            monkeypatch.setattr(asyncio, "sleep", sleep)
            with pytest.raises(asyncio.CancelledError):
                await worker.run()
            assert pauses == [5, 5, 7]

    asyncio.run(go())


def test_reminders_are_set_once_and_never_twice() -> None:
    async def go() -> None:
        async with open_redis() as redis:
            await redis.delete(KEY)
            schedule = OrderScheduleRepo(redis)
            assert await schedule.claim() == Claim([], None)
            pair = (uuid4(), uuid4())
            await schedule.add(*pair, timedelta(0))
            await schedule.add(*pair, timedelta(hours=1))
            await asyncio.sleep(0.01)
            claims = await asyncio.gather(*(schedule.claim() for _ in range(4)))
            assert sorted(len(claim.due) for claim in claims) == [0, 0, 0, 1]
            await schedule.move(*pair, timedelta(0))
            await asyncio.sleep(0.01)
            assert (await schedule.claim()).due == [pair]
            await schedule.remove(*pair)
            assert await redis.zcard(KEY) == 0

    asyncio.run(go())
