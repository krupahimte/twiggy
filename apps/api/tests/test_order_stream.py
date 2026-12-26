"""Watching an order live, including lost connections."""

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message

from tests.browser import SITE, Browser, with_app
from tests.helpers import open_redis
from tests.test_cart_routes import menu
from tests.test_order_preview import customer
from tests.test_order_routes import ordered
from tests.test_token_routes import new_token
from twiggy.domain.errors import RedisUnavailableError
from twiggy.repositories.order_channel_repo import OrderChannelRepo
from twiggy.services import order_service
from twiggy.workers.order_simulator import OrderSimulator

pytestmark = pytest.mark.usefixtures("app_login")


class Stream:
    """One open connection. Reads events while the app is still sending."""

    def __init__(self) -> None:
        self.sent: asyncio.Queue[Message] = asyncio.Queue()
        self.gone = asyncio.Event()
        self.status = 0
        self.headers = Headers()

    async def next(self) -> dict[str, str] | None:
        """Return the next event, or None at the end."""
        async with asyncio.timeout(10):
            message = await self.sent.get()
        if not message.get("more_body"):
            return None
        text = message["body"].decode()
        assert text.endswith("\n\n")
        fields = [line.partition(": ") for line in text.strip().split("\n")]
        return {name: value for name, _, value in fields}

    async def rest(self) -> list[dict[str, str]]:
        found = []
        while event := await self.next():
            found.append(event)
        return found


@asynccontextmanager
async def watching(
    me: Browser, of: object, kind: str = "orders", **headers: str
) -> AsyncIterator[Stream]:
    stream = Stream()
    cookies = "; ".join(f"{k}={v}" for k, v in me.cookies.items())
    given = {"origin": SITE, "cookie": cookies} | {
        name.replace("_", "-"): value for name, value in headers.items()
    }
    asked = False

    async def receive() -> Message:
        nonlocal asked
        if not asked:
            asked = True
            return {"type": "http.request", "body": b"", "more_body": False}
        await stream.gone.wait()
        return {"type": "http.disconnect"}

    scope = {
        "type": "http",
        "method": "GET",
        "path": f"/events/{kind}/{of}",
        "query_string": b"",
        "client": (me.address, 50000),
        "headers": [(k.lower().encode(), v.encode()) for k, v in given.items()],
    }
    running = asyncio.ensure_future(me.app(scope, receive, stream.sent.put))
    try:
        async with asyncio.timeout(10):
            start = await stream.sent.get()
        stream.status, stream.headers = start["status"], Headers(raw=start["headers"])
        yield stream
    finally:
        stream.gone.set()
        async with asyncio.timeout(10):
            await running


@pytest.fixture
def still(monkeypatch: pytest.MonkeyPatch) -> None:
    """Nothing moves unless the test says so."""

    async def idle(self: object) -> None:
        await asyncio.Event().wait()

    monkeypatch.setattr(OrderSimulator, "run", idle)


def service(app: Any) -> Any:
    return app.app.state.order_service


def test_from_preview_to_delivery(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ORDER_STEP_SECONDS", "0.3")
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, _ = await customer(app)
        order_id = await ordered(me, ids["idli"])
        async with watching(me, order_id) as stream:
            assert stream.status == 200
            assert stream.headers["content-type"].startswith("text/event-stream")
            assert stream.headers["cache-control"] == "no-cache, no-transform"
            events = await stream.rest()
        timeline = (await me.send("GET", f"/orders/{order_id}"))[1]["timeline"]
        assert [event["event"] for event in events] == ["status_changed"] * 4 + ["delivered"]
        data = [json.loads(event["data"]) for event in events]
        assert data[:4] == [{"status": e["status"], "at": e["at"]} for e in timeline[:4]]
        assert [d["status"] for d in data[:4]] == [
            "PLACED",
            "ACCEPTED",
            "PREPARING",
            "OUT_FOR_DELIVERY",
        ]
        assert data[4] == {"at": timeline[4]["at"]}

        # A browser that saw it all is told to stop. One that missed the end gets it.
        async with watching(me, order_id, Last_Event_ID=events[-1]["id"]) as stream:
            assert stream.status == 204
        async with watching(me, order_id, Last_Event_ID=events[2]["id"]) as stream:
            assert await stream.rest() == events[3:]
        for unknown in (str(uuid4()), "nonsense"):
            async with watching(me, order_id, Last_Event_ID=unknown) as stream:
                assert await stream.rest() == events

    with_app(monkeypatch, work)


@pytest.mark.usefixtures("still")
def test_reconnecting_continues_where_it_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        order_id = await ordered(me, ids["idli"])
        channel = f"order:{order_id}"

        async def step() -> None:
            await service(app).advance(user_id, UUID(order_id), timedelta(0))

        async with open_redis() as redis:
            async with watching(me, order_id) as stream, watching(me, order_id) as second:
                first = await stream.next()
                assert first and json.loads(first["data"])["status"] == "PLACED"
                assert await second.next() == first
                await step()
                seen = await stream.next()
                assert seen and json.loads(seen["data"])["status"] == "ACCEPTED"
                assert await second.next() == seen
                # Heard twice, told once: the next event is the next step.
                await redis.publish(channel, "ACCEPTED")
                await step()
                then = await stream.next()
                assert then and json.loads(then["data"])["status"] == "PREPARING"
            # Closing the connection also ends the subscription, once Redis notices.
            async with asyncio.timeout(10):
                while dict(await redis.pubsub_numsub(channel)) != {channel: 0}:
                    await asyncio.sleep(0.02)

            async with watching(me, order_id, Last_Event_ID=seen["id"]) as stream:
                missed = await stream.next()
                assert missed and json.loads(missed["data"])["status"] == "PREPARING"

    with_app(monkeypatch, work)


@pytest.mark.usefixtures("still")
def test_cancelling_ends_the_stream(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, _ = await customer(app)
        order_id = await ordered(me, ids["idli"])
        async with watching(me, order_id) as stream:
            await stream.next()
            body = {"reason": "too\nslow"}
            assert (await me.send("POST", f"/orders/{order_id}/cancel", body))[0] == 200
            (event,) = await stream.rest()
        assert event["event"] == "cancelled"
        assert json.loads(event["data"])["reason"] == "too\nslow"

    with_app(monkeypatch, work)


@pytest.mark.usefixtures("still")
def test_lost_announcement_is_made_up_for(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={})
    monkeypatch.setattr(order_service, "KEEP_ALIVE", timedelta(seconds=0.3))

    async def silent(self: object, *args: object) -> None: ...

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        order_id = await ordered(me, ids["idli"])
        async with watching(me, order_id) as stream:
            await stream.next()
            assert await stream.next() == {"": "keep-alive"}
            monkeypatch.setattr(OrderChannelRepo, "publish", silent)
            await service(app).advance(user_id, UUID(order_id), timedelta(0))
            async with asyncio.timeout(5):
                while (event := await stream.next()) == {"": "keep-alive"}:
                    pass
            assert event and json.loads(event["data"])["status"] == "ACCEPTED"

            # After a while the client has to come back, and prove again who it is.
            monkeypatch.setattr(order_service, "LONGEST_STREAM", timedelta(0))
            assert [e for e in await stream.rest() if "event" in e] == []

    with_app(monkeypatch, work)


@pytest.mark.usefixtures("still")
def test_redis_failing_ends_the_stream_cleanly(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={})

    @asynccontextmanager
    async def broken(self: object, order_id: UUID) -> AsyncIterator[None]:
        raise RedisUnavailableError
        yield

    async def work(app: ASGIApp) -> None:
        me, _ = await customer(app)
        order_id = await ordered(me, ids["idli"])
        monkeypatch.setattr(OrderChannelRepo, "listen", broken)
        async with watching(me, order_id) as stream:
            assert (stream.status, await stream.rest()) == (200, [])

    with_app(monkeypatch, work)


@pytest.mark.usefixtures("still")
def test_only_the_owner_can_watch(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, _ = await customer(app)
        other, _ = await customer(app)
        order_id = await ordered(me, ids["idli"])
        for who, wanted, status in (
            (other, order_id, 404),
            (me, str(uuid4()), 404),
            (Browser(app), order_id, 401),
        ):
            async with watching(who, wanted) as stream:
                assert stream.status == status
        bearer = f"Bearer {(await new_token(me))['token']}"
        async with watching(Browser(app), order_id, Authorization=bearer) as stream:
            assert await stream.next()

    with_app(monkeypatch, work)
