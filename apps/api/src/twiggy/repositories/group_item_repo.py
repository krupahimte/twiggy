"""The dishes in a group's cart. Writes only what the guardrail approved.

Works inside the caller's transaction, so the check and the write cannot come apart.
"""

from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy.db import models
from twiggy.domain.cart import ApprovedRemoval
from twiggy.domain.group import ApprovedGroupItem, GroupLine


class GroupItemRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def lines(self, group_id: UUID) -> list[GroupLine]:
        """List the dishes with their current names and prices, oldest first."""
        stmt = (
            select(
                models.GroupCartItem.id,
                models.GroupCartItem.dish_id,
                models.Dish.restaurant_id,
                models.Dish.name.label("dish_name"),
                models.GroupCartItem.quantity,
                models.Dish.price_paise,
                models.GroupCartItem.participant_id,
                models.GroupCartItem.is_shared,
            )
            .join(models.Dish, models.Dish.id == models.GroupCartItem.dish_id)
            .where(models.GroupCartItem.group_cart_id == group_id)
            .order_by(models.GroupCartItem.created_at, models.GroupCartItem.id)
        )
        return [GroupLine.model_validate(row) for row in await self.session.execute(stmt)]

    async def add(self, group_id: UUID, approved: ApprovedGroupItem) -> None:
        """Set the quantity of a participant's dish, adding it if it is new."""
        new = {"quantity": approved.quantity, "is_shared": approved.is_shared}
        await self.session.execute(
            insert(models.GroupCartItem)
            .values(
                group_cart_id=group_id,
                participant_id=approved.participant_id,
                dish_id=approved.dish_id,
                **new,
            )
            .on_conflict_do_update(
                index_elements=["group_cart_id", "participant_id", "dish_id"], set_=new
            )
        )

    async def change(self, group_id: UUID, approved: ApprovedGroupItem) -> None:
        """Change a dish that is there. The host may do this for others, but not add for them."""
        await self.session.execute(
            update(models.GroupCartItem)
            .where(
                models.GroupCartItem.group_cart_id == group_id,
                models.GroupCartItem.participant_id == approved.participant_id,
                models.GroupCartItem.dish_id == approved.dish_id,
            )
            .values(quantity=approved.quantity, is_shared=approved.is_shared)
        )

    async def remove(self, group_id: UUID, approved: ApprovedRemoval) -> None:
        await self.session.execute(
            delete(models.GroupCartItem).where(
                models.GroupCartItem.group_cart_id == group_id,
                models.GroupCartItem.id.in_(approved.item_ids),
            )
        )
