"""Dishes. The same for every user, so no query here sets one."""

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import ColumnElement, not_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from twiggy.db.models import Dish, Restaurant
from twiggy.db.session import transaction
from twiggy.domain.cart import Offer
from twiggy.domain.catalog import Position
from twiggy_schemas import entities
from twiggy_schemas.catalog import MenuQuery


def _filters(query: MenuQuery) -> list[ColumnElement[bool]]:
    found: list[ColumnElement[bool]] = []
    if query.is_veg is not None:
        found.append(Dish.is_veg.is_(query.is_veg))
    if query.max_price_paise is not None:
        found.append(Dish.price_paise <= query.max_price_paise)
    if query.allergens_exclude:
        found.append(not_(Dish.allergens.overlap([a.value for a in query.allergens_exclude])))
    return found


async def read_offers(session: AsyncSession, dish_ids: Collection[UUID]) -> dict[UUID, Offer]:
    """Read dishes as they are right now, because a cached menu can be a minute old.

    Works inside the caller's transaction, so that a cart is judged by the same facts it is
    changed with.
    """
    stmt = (
        select(Dish, Restaurant.is_open)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .where(Dish.id.in_(dish_ids))
    )
    rows = await session.execute(stmt)
    return {dish.id: Offer(entities.Dish.model_validate(dish), is_open) for dish, is_open in rows}


class DishRepo:
    def __init__(self, factory: async_sessionmaker[AsyncSession]) -> None:
        self.factory = factory

    async def menu(
        self, restaurant_id: UUID, query: MenuQuery, after: Position | None, limit: int
    ) -> list[entities.Dish]:
        """List the dishes that can be ordered, from the best rating down."""
        stmt = (
            select(Dish)
            .where(Dish.restaurant_id == restaurant_id, Dish.is_available, *_filters(query))
            .order_by(Dish.rating.desc(), Dish.id.desc())
            .limit(limit)
        )
        if after:
            stmt = stmt.where(tuple_(Dish.rating, Dish.id) < (after.rating, after.id))
        async with transaction(self.factory) as session:
            return [entities.Dish.model_validate(row) for row in await session.scalars(stmt)]

    async def get(self, dish_id: UUID) -> entities.Dish | None:
        """Return a dish even if it is sold out."""
        async with transaction(self.factory) as session:
            row = await session.get(Dish, dish_id)
            return None if row is None else entities.Dish.model_validate(row)
