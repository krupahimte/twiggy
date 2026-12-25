"""Orders. Every query names the user, and row-level security checks it again."""

from uuid import UUID

from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy.db import models
from twiggy.domain.order import ApprovedOrder
from twiggy_schemas.enums import OrderStatus
from twiggy_schemas.order import OrderDetail, OrderEventResponse, OrderItemResponse

KEY = "idempotency_key"


class OrderRows:
    """Reads and writes inside the caller's transaction."""

    def __init__(self, session: AsyncSession, user_id: UUID, field_key: SecretStr) -> None:
        self.session = session
        self.user_id = user_id
        self.field_key = field_key

    async def place(self, approved: ApprovedOrder, address_enc: bytes, key: str) -> OrderDetail:
        """Write the order with its names and prices as they are now."""
        snapshot = approved.snapshot
        order = models.Order(
            user_id=self.user_id,
            restaurant_id=snapshot.restaurant.id,
            status=OrderStatus.PLACED.value,
            total_paise=snapshot.total_paise,
            # Unique in the table, so a mistake in this code still cannot order twice.
            confirmation_id=approved.confirmation_id,
            delivery_address_enc=address_enc,
            eta_minutes=approved.eta_minutes,
            meta={KEY: key},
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
        self.add_event(order.id, OrderStatus.PLACED)
        await self.session.flush()
        return await self.detail(order.id)

    def add_event(self, order_id: UUID, status: OrderStatus, note: str | None = None) -> None:
        # The real time and not the transaction's start: one that waited for a lock started
        # earlier than the change it waited for, and the timeline would be out of order.
        at = func.clock_timestamp()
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

    async def detail(self, order_id: UUID) -> OrderDetail:
        """Read a whole order. It must exist."""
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
        order, restaurant, address = (await self.session.execute(stmt)).one()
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
