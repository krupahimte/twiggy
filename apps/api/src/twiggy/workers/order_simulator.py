"""Stands in for restaurants and couriers: moves each order one step further on a timer.

Runs inside the API. Several servers may each run one, because Postgres refuses a step that is
not due yet.
"""

import asyncio
from datetime import timedelta

import structlog

from twiggy.domain.errors import UpstreamError
from twiggy.repositories.order_schedule_repo import OrderScheduleRepo
from twiggy.services.order_service import OrderService

RETRY = timedelta(seconds=5)

log = structlog.stdlib.get_logger(__name__)


class OrderSimulator:
    def __init__(self, orders: OrderService, schedule: OrderScheduleRepo, step: timedelta) -> None:
        self.orders = orders
        self.schedule = schedule
        self.step = step

    async def run(self) -> None:
        """Work until cancelled."""
        while True:
            try:
                pause = await self.tick()
            except UpstreamError:
                log.warning("order_simulator_waiting", exc_info=True)
                pause = RETRY
            except Exception:
                # Orders would silently stop moving if this loop ended.
                log.exception("order_simulator_failed")
                pause = RETRY
            await asyncio.sleep(pause.total_seconds())

    async def tick(self) -> timedelta:
        """Move every order that is due, and return how long to sleep.

        Never longer than one step. A new order is first due after a full step, so none is
        missed, and an idle server asks Redis only that often.
        """
        claim = await self.schedule.claim()
        waits = [self.step]
        if claim.next is not None:
            waits.append(claim.next)
        for user_id, order_id in claim.due:
            try:
                wait = await self.orders.advance(user_id, order_id, self.step)
            except Exception:
                # The others should not wait for this one. Its turn comes again after the lease.
                log.exception("order_step_failed", order_id=str(order_id))
                continue
            if wait is None:
                await self.schedule.remove(user_id, order_id)
            else:
                await self.schedule.move(user_id, order_id, wait)
                waits.append(wait)
        return min(waits)
