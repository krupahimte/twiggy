"""The last moments of a confirmation, set by the clock and never by waiting."""

import asyncio
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import DateTime, func, literal, select, text
from starlette.types import ASGIApp

from tests.browser import with_app
from tests.helpers import holding, open_redis, queued
from tests.test_cart_routes import menu
from tests.test_cart_service import owner
from tests.test_order_place import orders_of, place, previewed, refused
from tests.test_order_preview import customer, fill, rows
from twiggy.db.models import Confirmation
from twiggy.repositories import confirmation_repo

pytestmark = pytest.mark.usefixtures("app_login")

TICK = timedelta(microseconds=1)


class Clock:
    """The SQL functions as they are, except that one of Postgres's clocks shows a chosen time."""

    def __init__(self, name: str, at: datetime) -> None:
        self.name = name
        self.at = at

    def __getattr__(self, name: str) -> Any:
        if name == self.name:
            return lambda: literal(self.at, DateTime(timezone=True))
        return getattr(func, name)


async def end_of(confirmation_id: str) -> datetime:
    (row,) = await rows(
        select(Confirmation.expires_at).where(Confirmation.id == UUID(confirmation_id))
    )
    end: datetime = row.expires_at
    return end


def test_placing_works_until_the_last_microsecond(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        await fill(me, ids["idli"])
        confirmation = await previewed(me)
        end = await end_of(confirmation)

        def at(moment: datetime) -> None:
            # The time of the check, and not of the start of its transaction.
            monkeypatch.setattr(confirmation_repo, "func", Clock("clock_timestamp", moment))

        for late in (end + TICK, end):
            at(late)
            assert await refused(me, confirmation) == (410, "CONFIRMATION_EXPIRED")
        assert await orders_of(user_id) == 0
        # Being refused did not use it up.
        at(end - TICK)
        assert (await place(me, confirmation))[0] == 201

    with_app(monkeypatch, work)


def test_preview_starts_over_at_the_end_and_not_before(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, _ = await customer(app)
        await fill(me, ids["idli"])
        first = await previewed(me)
        end = await end_of(first)
        monkeypatch.setattr(confirmation_repo, "func", Clock("now", end - TICK))
        assert await previewed(me) == first
        monkeypatch.setattr(confirmation_repo, "func", Clock("now", end))
        second = await previewed(me)
        assert second != first
        assert await end_of(second) == end + timedelta(seconds=120)

    with_app(monkeypatch, work)


def test_asking_again_does_not_buy_time(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, _ = await customer(app)
        await fill(me, ids["idli"])
        shown = (await me.send("POST", "/orders/preview"))[1]
        confirmation = shown["confirmation_id"]
        async with open_redis() as redis:
            ends = await redis.pexpiretime(f"confirmation:{confirmation}")
            assert (await me.send("POST", "/orders/preview"))[1] == shown
            assert await redis.pexpiretime(f"confirmation:{confirmation}") == ends
        # Redis keeps it for as long as the user was told, to the millisecond.
        end = datetime.fromisoformat(shown["expires_at"]).timestamp() * 1000
        assert end == pytest.approx((await end_of(confirmation)).timestamp() * 1000)
        assert end - 1 < ends <= end

    with_app(monkeypatch, work)


def test_time_running_out_in_line_counts(monkeypatch: pytest.MonkeyPatch) -> None:
    """The request came in time, but had to wait for another one until it was too late."""
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        await fill(me, ids["idli"])
        confirmation = await previewed(me)
        await owner(
            text(
                "UPDATE confirmations SET created_at = created_at - interval '3 minutes', "
                f"expires_at = clock_timestamp() + interval '2 s' WHERE id = '{confirmation}'"
            )
        )
        mine = Confirmation.id == UUID(confirmation)
        over = select(Confirmation.expires_at <= func.clock_timestamp()).where(mine)
        async with holding(select(Confirmation.id).where(mine).with_for_update()) as conn:
            waiting = asyncio.create_task(refused(me, confirmation))
            await queued(conn, 1)
            async with asyncio.timeout(20):
                while not await conn.scalar(over):
                    await asyncio.sleep(0.05)
        assert await waiting == (410, "CONFIRMATION_EXPIRED")
        assert await orders_of(user_id) == 0

    with_app(monkeypatch, work)


def test_retry_after_the_end_still_gets_its_order(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        await fill(me, ids["idli"])
        confirmation, key = await previewed(me), uuid4().hex
        first = await place(me, confirmation, key)
        assert first[0] == 201
        await owner(
            text(
                "UPDATE confirmations SET created_at = created_at - interval '3 minutes', "
                f"expires_at = expires_at - interval '3 minutes' WHERE id = '{confirmation}'"
            )
        )
        assert await place(me, confirmation, key) == first
        # Used is the more useful answer than expired: there is an order.
        assert await refused(me, confirmation) == (422, "CONFIRMATION_CONSUMED")
        assert await orders_of(user_id) == 1

    with_app(monkeypatch, work)
