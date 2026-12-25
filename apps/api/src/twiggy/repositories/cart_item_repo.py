"""The dishes in a cart. Writes only what the guardrail approved.

Works inside the caller's transaction, so the check and the write cannot come apart.
"""

from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy.db import models
from twiggy.domain.cart import ApprovedItem, ApprovedRemoval, CartLine


class CartItemRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def lines(self, cart_id: UUID) -> list[CartLine]:
        """List the dishes with their current names and prices, oldest first."""
        stmt = (
            select(
                models.CartItem.id,
                models.CartItem.dish_id,
                models.Dish.restaurant_id,
                models.Dish.name.label("dish_name"),
                models.CartItem.quantity,
                models.Dish.price_paise,
            )
            .join(models.Dish, models.Dish.id == models.CartItem.dish_id)
            .where(models.CartItem.cart_id == cart_id)
            .order_by(models.CartItem.created_at, models.CartItem.id)
        )
        return [CartLine.model_validate(row) for row in await self.session.execute(stmt)]

    async def put(self, cart_id: UUID, approved: ApprovedItem) -> None:
        """Set the quantity of a dish, adding it if it is new."""
        stmt = (
            insert(models.CartItem)
            .values(cart_id=cart_id, dish_id=approved.dish_id, quantity=approved.quantity)
            .on_conflict_do_update(
                index_elements=["cart_id", "dish_id"], set_={"quantity": approved.quantity}
            )
        )
        await self.session.execute(stmt)

    async def remove(self, cart_id: UUID, approved: ApprovedRemoval) -> None:
        stmt = delete(models.CartItem).where(
            models.CartItem.cart_id == cart_id, models.CartItem.id.in_(approved.item_ids)
        )
        await self.session.execute(stmt)
