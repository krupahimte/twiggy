"""Orders. Every query names the user, and row-level security checks it again."""

from collections.abc import Sequence
from datetime import datetime, timedelta
from uuid import UUID

from pydantic import SecretStr
from sqlalchemy import func, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from twiggy.db import models
from twiggy.db.session import user_session
from twiggy.domain.errors import OrderNotCancellableError, OrderNotFoundError
from twiggy.domain.order import (
    CANCELLABLE,
    NEXT_STATUS,
    ApprovedOrder,
    GroupPart,
    OrderPosition,
    Progress,
)
from twiggy_schemas import entities
from twiggy_schemas.enums import OrderSource, OrderStatus
from twiggy_schemas.order import OrderDetail, OrderEventResponse, OrderItemResponse, OrderSummary

KEY = "idempotency_key"


class OrderRows:
    """Reads and writes inside the caller's transaction."""

    def __init__(self, session: AsyncSession, user_id: UUID, field_key: SecretStr) -> None:
        self.session = session
        self.user_id = user_id
        self.field_key = field_key

    async def place(
        self, approved: ApprovedOrder, address_enc: bytes, key: str, part: GroupPart | None
    ) -> OrderDetail:
        """Write the order with its names and prices as they are now."""
        snapshot, now = approved.snapshot, await self.now()
        order = models.Order(
            user_id=self.user_id,
            restaurant_id=snapshot.restaurant.id,
            status=OrderStatus.PLACED.value,
            total_paise=snapshot.total_paise,
            # Unique in the table, so a mistake in this code still cannot order twice.
            confirmation_id=approved.confirmation_id,
            delivery_address_enc=address_enc,
            eta_minutes=approved.eta_minutes,
            placed_at=now,
            meta={KEY: key},
            source=(OrderSource.GROUP if part else OrderSource.SOLO).value,
            group_id=part.group_id if part else None,
            group_metadata=part.breakdown if part else None,
        )
        self.session.add(order)
        # The row rules let items and events in only once their order exists.
        await self.session.flush()
        self.session.add_all(
            models.OrderItem(
                order_id=order.id,
                dish_id=item.dish_id,
                dish_name=item.dish_name,
                quantity=item.quantity,
                price_paise_at_order=item.price_paise,
            )
            for item in snapshot.items
        )
        self.add_event(order.id, OrderStatus.PLACED, now)
        await self.session.flush()
        return await self.detail(order.id)

    async def now(self) -> datetime:
        """The real time and not the transaction's start.

        A change that waited for a lock started earlier than the one it waited for, and the
        timeline would be out of order. So call this after locking.
        """
        now: datetime = (await self.session.scalars(select(func.clock_timestamp()))).one()
        return now

    def add_event(
        self, order_id: UUID, status: OrderStatus, at: datetime, note: str | None = None
    ) -> None:
        self.session.add(
            models.OrderEvent(order_id=order_id, status=status.value, at=at, note=note)
        )

    async def placed_with(self, confirmation_id: UUID, key: str) -> UUID | None:
        """Find the order made from this confirmation by a request with this key."""
        stmt = select(models.Order.id).where(
            models.Order.user_id == self.user_id,
            models.Order.confirmation_id == confirmation_id,
            models.Order.meta[KEY].astext == key,
        )
        return await self.session.scalar(stmt)

    async def key_used(self, key: str, within: timedelta) -> bool:
        """Whether a request with this key made any order lately."""
        stmt = select(models.Order.id).where(
            models.Order.user_id == self.user_id,
            models.Order.placed_at > await self.now() - within,
            models.Order.meta[KEY].astext == key,
        )
        return await self.session.scalar(stmt.limit(1)) is not None

    async def lock(self, order_id: UUID) -> models.Order | None:
        """Read an order and make every other change to it wait."""
        stmt = (
            select(models.Order)
            .where(models.Order.id == order_id, models.Order.user_id == self.user_id)
            .with_for_update()
        )
        return await self.session.scalar(stmt)

    async def detail(self, order_id: UUID) -> OrderDetail:
        """Read a whole order."""
        stmt = (
            select(
                models.Order,
                models.Restaurant,
                func.pgp_sym_decrypt(
                    models.Order.delivery_address_enc, self.field_key.get_secret_value()
                ),
            )
            .join(models.Restaurant, models.Restaurant.id == models.Order.restaurant_id)
            .where(models.Order.id == order_id, models.Order.user_id == self.user_id)
        )
        found = (await self.session.execute(stmt)).one_or_none()
        if found is None:
            raise OrderNotFoundError
        order, restaurant, address = found
        items = await self.session.scalars(
            select(models.OrderItem)
            .where(models.OrderItem.order_id == order_id)
            .order_by(models.OrderItem.id)
        )
        return OrderDetail(
            id=order.id,
            status=order.status,
            restaurant={"id": restaurant.id, "name": restaurant.name},
            total_paise=order.total_paise,
            eta_minutes=order.eta_minutes,
            source=order.source,
            group_id=order.group_id,
            placed_at=order.placed_at,
            items=[OrderItemResponse.model_validate(item) for item in items],
            timeline=[OrderEventResponse.model_validate(e) for e in await self.events(order_id)],
            accepted_at=order.accepted_at,
            delivered_at=order.delivered_at,
            cancelled_at=order.cancelled_at,
            cancel_reason=order.cancel_reason,
            delivery_address=address,
        )

    async def events(self, order_id: UUID) -> list[models.OrderEvent]:
        stmt = (
            select(models.OrderEvent)
            .where(models.OrderEvent.order_id == order_id)
            .order_by(models.OrderEvent.at, models.OrderEvent.id)
        )
        return list(await self.session.scalars(stmt))


class OrderRepo:
    """Each method is one transaction."""

    def __init__(self, factory: async_sessionmaker[AsyncSession], field_key: SecretStr) -> None:
        self.factory = factory
        self.field_key = field_key

    async def get(self, user_id: UUID, order_id: UUID) -> OrderDetail:
        async with user_session(self.factory, user_id) as session:
            return await OrderRows(session, user_id, self.field_key).detail(order_id)

    async def page(
        self,
        user_id: UUID,
        statuses: Sequence[OrderStatus] | None,
        after: OrderPosition | None,
        limit: int,
    ) -> list[OrderSummary]:
        """List orders, newest first."""
        stmt = (
            select(models.Order, models.Restaurant.name)
            .join(models.Restaurant, models.Restaurant.id == models.Order.restaurant_id)
            .where(models.Order.user_id == user_id)
            .order_by(models.Order.placed_at.desc(), models.Order.id.desc())
            .limit(limit)
        )
        if statuses:
            stmt = stmt.where(models.Order.status.in_([status.value for status in statuses]))
        if after:
            place = tuple_(models.Order.placed_at, models.Order.id)
            stmt = stmt.where(place < (after.placed_at, after.id))
        async with user_session(self.factory, user_id) as session:
            return [
                OrderSummary(
                    id=order.id,
                    status=order.status,
                    restaurant={"id": order.restaurant_id, "name": name},
                    total_paise=order.total_paise,
                    eta_minutes=order.eta_minutes,
                    source=order.source,
                    group_id=order.group_id,
                    placed_at=order.placed_at,
                )
                for order, name in await session.execute(stmt)
            ]

    async def cancel(self, user_id: UUID, order_id: UUID, reason: str | None) -> OrderDetail:
        async with user_session(self.factory, user_id) as session:
            rows = OrderRows(session, user_id, self.field_key)
            order = await rows.lock(order_id)
            if order is None:
                raise OrderNotFoundError
            if order.status not in CANCELLABLE:
                raise OrderNotCancellableError({"status": order.status})
            now = await rows.now()
            order.status = OrderStatus.CANCELLED.value
            order.cancelled_at, order.cancel_reason = now, reason
            rows.add_event(order_id, OrderStatus.CANCELLED, now, reason)
            await session.flush()
            return await rows.detail(order_id)

    async def events(self, user_id: UUID, order_id: UUID) -> list[entities.OrderEvent]:
        """List what happened so far. Empty if this user has no such order."""
        async with user_session(self.factory, user_id) as session:
            rows = OrderRows(session, user_id, self.field_key)
            return [entities.OrderEvent.model_validate(e) for e in await rows.events(order_id)]

    async def advance(self, user_id: UUID, order_id: UUID, step: timedelta) -> Progress:
        """Move an order to its next status, if it has been in this one for a whole step."""
        async with user_session(self.factory, user_id) as session:
            rows = OrderRows(session, user_id, self.field_key)
            order = await rows.lock(order_id)
            status = NEXT_STATUS.get(OrderStatus(order.status)) if order else None
            if order is None or status is None:
                return Progress(None, None)
            now = await rows.now()
            due = (await rows.events(order_id))[-1].at + step
            if now < due:
                return Progress(None, due - now)
            order.status = status.value
            if status is OrderStatus.ACCEPTED:
                order.accepted_at = now
            if status is OrderStatus.DELIVERED:
                order.delivered_at = now
            rows.add_event(order_id, status, now)
        return Progress(status, step if status in NEXT_STATUS else None)
