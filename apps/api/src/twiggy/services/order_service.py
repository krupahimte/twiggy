"""Placing orders, exactly once each, and what happens to them afterwards."""

from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from hashlib import sha256
from time import monotonic
from uuid import UUID

import structlog

from twiggy.domain.errors import (
    AddressRequiredError,
    ConfirmationInvalidError,
    DatabaseUnavailableError,
    IdempotencyKeyReusedError,
    RedisUnavailableError,
    TwiggyError,
)
from twiggy.domain.order import (
    NEXT_STATUS,
    Meal,
    OrderPosition,
    OrderSlice,
    Preview,
    Snapshot,
    Ticket,
)
from twiggy.repositories.checkout_repo import Basket, Checkout, CheckoutRepo
from twiggy.repositories.idempotency_repo import TTL as KEY_TTL
from twiggy.repositories.idempotency_repo import IdempotencyRepo
from twiggy.repositories.order_channel_repo import OrderChannelRepo
from twiggy.repositories.order_repo import OrderRepo
from twiggy.repositories.order_schedule_repo import OrderScheduleRepo
from twiggy.services.confirmation_service import ConfirmationService
from twiggy.services.critic_service import CriticService
from twiggy.services.guardrail_service import Guard, GuardrailService
from twiggy_schemas.entities import OrderEvent
from twiggy_schemas.enums import OrderStatus
from twiggy_schemas.order import OrderDetail, OrderQuery

# Proxies close a connection that stays silent for longer. Each time, the order is also read
# again, in case an announcement was lost.
KEEP_ALIVE = timedelta(seconds=15)
# Then the client connects again, which checks once more that it may.
LONGEST_STREAM = timedelta(minutes=30)

log = structlog.stdlib.get_logger(__name__)


@dataclass(frozen=True)
class Wanted:
    """What a request to place an order asks for."""

    confirmation_id: UUID
    ticket: Ticket | None
    budget_confirmed: bool
    key: str
    group_id: UUID | None


@dataclass(frozen=True)
class Ready:
    """An order that nothing speaks against, as of now."""

    preview: Preview
    meals: tuple[Meal, ...]
    address_enc: bytes
    cart: Basket


def _as_placed(order: OrderDetail) -> OrderDetail:
    """Undo what happened since, so a repeated request gets the original answer."""
    return order.model_copy(
        update={
            "status": OrderStatus.PLACED,
            "timeline": order.timeline[:1],
            "accepted_at": None,
            "delivered_at": None,
            "cancelled_at": None,
            "cancel_reason": None,
        }
    )


def _unseen(events: list[OrderEvent], last: str | None) -> list[OrderEvent]:
    """Return what came after the event with this ID, or everything if it is not one of them."""
    ids = [str(event.id) for event in events]
    return events[ids.index(last) + 1 :] if last in ids else events


class OrderService:
    def __init__(
        self,
        checkouts: CheckoutRepo,
        confirmations: ConfirmationService,
        keys: IdempotencyRepo,
        orders: OrderRepo,
        schedule: OrderScheduleRepo,
        channel: OrderChannelRepo,
        guardrail: GuardrailService,
        critic: CriticService,
        step: timedelta,
        delivered: Callable[[UUID, UUID], None],
    ) -> None:
        self.checkouts = checkouts
        self.confirmations = confirmations
        self.keys = keys
        self.orders = orders
        self.schedule = schedule
        self.channel = channel
        self.guardrail = guardrail
        self.critic = critic
        self.step = step
        self.delivered = delivered

    async def get(self, user_id: UUID, order_id: UUID) -> OrderDetail:
        order = await self.orders.get(user_id, order_id)
        if order.status in NEXT_STATUS:
            # Redis may have lost its reminder, and the order would never arrive.
            await self._best_effort(order_id, self.schedule.add(user_id, order_id, self.step))
        return order

    async def history(
        self, user_id: UUID, query: OrderQuery, after: OrderPosition | None
    ) -> OrderSlice:
        # One more than asked for shows whether another page follows.
        found = await self.orders.page(user_id, query.status, after, query.limit + 1)
        kept = found[: query.limit]
        more = len(found) > query.limit
        last = OrderPosition(placed_at=kept[-1].placed_at, id=kept[-1].id) if more else None
        return OrderSlice(kept, last)

    async def cancel(self, user_id: UUID, order_id: UUID, reason: str | None) -> OrderDetail:
        """Cancel an order that nobody has started cooking."""
        order = await self.orders.cancel(user_id, order_id, reason)
        await self._best_effort(order_id, self.schedule.remove(user_id, order_id))
        await self._best_effort(order_id, self.channel.publish(order_id, order.status))
        return order

    async def has_news(self, user_id: UUID, order_id: UUID, last: str | None) -> bool:
        """Whether there is, or can still be, anything after the event `last`."""
        order = await self.get(user_id, order_id)
        events = await self.orders.events(user_id, order_id)
        return order.status in NEXT_STATUS or bool(_unseen(events, last))

    async def follow(
        self, user_id: UUID, order_id: UUID, last: str | None
    ) -> AsyncIterator[OrderEvent | None]:
        """Yield each event after `last` as it happens, and None when nothing did for a while.

        Announcements only say when to look. The events come from Postgres, so none is missed,
        doubled or out of order.
        """
        started = monotonic()
        # Listen first, then read: a change in between is then noticed.
        async with self.channel.listen(order_id) as changed:
            while True:
                events = await self.orders.events(user_id, order_id)
                for event in _unseen(events, last):
                    yield event
                    last = str(event.id)
                if not events or events[-1].status not in NEXT_STATUS:
                    return
                if monotonic() - started > LONGEST_STREAM.total_seconds():
                    return
                if not await changed(KEEP_ALIVE):
                    yield None

    async def advance(self, user_id: UUID, order_id: UUID, step: timedelta) -> timedelta | None:
        """Take the next step if it is due. Returns how long to wait, or None at the end."""
        progress = await self.orders.advance(user_id, order_id, step)
        if progress.moved_to:
            await self._best_effort(order_id, self.channel.publish(order_id, progress.moved_to))
        if progress.moved_to is OrderStatus.DELIVERED:
            self.delivered(user_id, order_id)
        return progress.wait

    async def _best_effort(self, order_id: UUID, work: Awaitable[None]) -> None:
        """Do something in Redis after Postgres was changed. The change stands either way."""
        try:
            await work
        except RedisUnavailableError:
            log.warning("order_redis_step_failed", order_id=str(order_id), exc_info=True)

    async def place(
        self,
        user_id: UUID,
        confirmation_id: UUID,
        budget_confirmed: bool,
        key: str,
        group_id: UUID | None = None,
    ) -> OrderDetail:
        """Turn a confirmation into an order. The same key again returns the same answer."""
        # Hashed, so its length is fixed whatever the caller chose.
        key = sha256(key.encode()).hexdigest()
        if not await self.keys.claim(user_id, key, str(confirmation_id)):
            raise IdempotencyKeyReusedError
        try:
            order = await self._place(user_id, confirmation_id, budget_confirmed, key, group_id)
        except DatabaseUnavailableError:
            # The order may have been saved just before the connection broke. Keep the key.
            raise
        except TwiggyError:
            # Nothing was ordered, so the key is free for another try.
            try:
                await self.keys.release(user_id, key)
            except RedisUnavailableError:
                # Why it was refused matters more. The same preview can still use this key.
                log.warning("order_key_not_released", exc_info=True)
            raise
        await self._best_effort(order.id, self.confirmations.close(confirmation_id))
        await self._best_effort(order.id, self.schedule.add(user_id, order.id, self.step))
        return order

    async def _place(
        self,
        user_id: UUID,
        confirmation_id: UUID,
        budget_confirmed: bool,
        key: str,
        group_id: UUID | None,
    ) -> OrderDetail:
        ticket = await self.confirmations.ticket(user_id, confirmation_id)
        wanted = Wanted(confirmation_id, ticket, budget_confirmed, key, group_id)
        async with self.guardrail.watch(
            user_id,
            "place_group_order" if group_id else "place_order",
            {"confirmation_id": str(confirmation_id), "budget_confirmed": budget_confirmed},
        ) as guard:
            # Everything is checked twice. The critic takes seconds, and a transaction must not
            # stay open that long. The first round also keeps hopeless orders from reaching it.
            async with self.checkouts.start(user_id) as checkout:
                ready = await self._check(checkout, guard, wanted)
            if isinstance(ready, OrderDetail):
                return ready
            reviewed = await self.critic.review(ready.meals)
            async with self.checkouts.start(user_id) as checkout:
                ready = await self._check(checkout, guard, wanted)
                if isinstance(ready, OrderDetail):
                    return ready
                approved = guard.order(ready.meals, confirmation_id, ready.preview, reviewed)
                order = await checkout.orders.place(
                    approved, ready.address_enc, key, ready.cart.part()
                )
                await checkout.confirmations.consume(confirmation_id)
                await ready.cart.close()
                return order

    async def _check(self, checkout: Checkout, guard: Guard, wanted: Wanted) -> Ready | OrderDetail:
        """Check that this can be ordered now. Returns the order if it was placed already."""
        # A second request for the same confirmation waits here until the first is done.
        found = await checkout.confirmations.lock(wanted.confirmation_id)
        if found and found.confirmation.consumed_at:
            mine = await checkout.orders.placed_with(wanted.confirmation_id, wanted.key)
            if mine:
                return _as_placed(await checkout.orders.detail(mine))
        preview = self.confirmations.redeem(found, wanted.ticket, wanted.group_id)
        agreed = preview.snapshot
        cart = await checkout.basket(wanted.group_id)
        if cart is None or cart.before.id != agreed.cart_id:
            raise ConfirmationInvalidError({"reason": "cart_changed"})
        # Redis may have forgotten the key, for example because a refused twin of the request that
        # made the order freed it. The cart's lock keeps the user's other orders out meanwhile.
        if await checkout.orders.key_used(wanted.key, KEY_TTL):
            raise IdempotencyKeyReusedError
        meals = guard.checkout(await cart.servings(), cart.before, preview, wanted.budget_confirmed)
        restaurant, _, _ = await checkout.restaurant(agreed.restaurant.id)
        if Snapshot.of(cart.before, restaurant) != agreed:
            # Someone agreed to other dishes or prices than the cart has now.
            raise ConfirmationInvalidError({"reason": "cart_changed"})
        home = await checkout.home()
        if home.address_enc is None:
            raise AddressRequiredError
        return Ready(preview, meals, home.address_enc, cart)
