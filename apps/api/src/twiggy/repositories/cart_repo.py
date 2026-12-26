"""Active carts. Every query names the user, and row-level security checks it again."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from twiggy.db import models
from twiggy.db.session import user_session
from twiggy.domain.cart import (
    ApprovedItem,
    ApprovedRemoval,
    CartState,
    Eater,
    Offer,
    Serving,
)
from twiggy.domain.order import GroupPart
from twiggy.repositories.cart_item_repo import CartItemRepo
from twiggy_schemas import entities
from twiggy_schemas.enums import CartStatus


async def _open(session: AsyncSession, user_id: UUID) -> UUID:
    """Return the active cart, created if needed, and lock it until the transaction ends."""
    # The update locks a row that was there already, and the trigger sets its `updated_at`.
    stmt = (
        insert(models.Cart)
        .values(user_id=user_id)
        .on_conflict_do_update(
            index_elements=["user_id"],
            index_where=text("status = 'active'"),
            set_={"user_id": user_id},
        )
        .returning(models.Cart.id)
    )
    return (await session.scalars(stmt)).one()


async def _state(session: AsyncSession, cart_id: UUID) -> CartState:
    changed = await session.execute(select(models.Cart.updated_at).where(models.Cart.id == cart_id))
    lines = await CartItemRepo(session).lines(cart_id)
    return CartState(id=cart_id, updated_at=changed.scalar_one(), lines=lines)


async def lock_active(session: AsyncSession, user_id: UUID) -> "CartEdit | None":
    """Lock the active cart without changing it, or return None if there is none."""
    stmt = (
        select(models.Cart.id)
        .where(models.Cart.user_id == user_id, models.Cart.status == "active")
        .with_for_update()
    )
    cart_id = await session.scalar(stmt)
    if cart_id is None:
        return None
    return CartEdit(session, user_id, await _state(session, cart_id))


class CartEdit:
    """One change to a locked cart. What it reads stays true until the change is saved."""

    def __init__(self, session: AsyncSession, user_id: UUID, before: CartState) -> None:
        self.session = session
        self.user_id = user_id
        self.before = before
        self.items = CartItemRepo(session)

    async def eater(self) -> Eater | None:
        """Read what this user can eat, or None without a profile."""
        # Shared lock: a new allergy is either seen here, or saved after this change.
        stmt = (
            select(models.Profile.diet, models.Profile.allergens)
            .where(models.Profile.user_id == self.user_id)
            .with_for_update(read=True)
        )
        row = (await self.session.execute(stmt)).one_or_none()
        if row is None:
            return None
        # Checked by the model's types, so an unknown value is an error and not a pass.
        return Eater.model_validate(row)

    async def offer(self, dish_id: UUID) -> Offer | None:
        """Read the dish from its table, because a cached menu can be a minute old."""
        stmt = (
            select(models.Dish, models.Restaurant.is_open)
            .join(models.Restaurant, models.Restaurant.id == models.Dish.restaurant_id)
            .where(models.Dish.id == dish_id)
        )
        row = (await self.session.execute(stmt)).one_or_none()
        return None if row is None else Offer(entities.Dish.model_validate(row[0]), row[1])

    async def offers(self) -> list[Offer]:
        """Read every dish in the cart as it is right now."""
        stmt = (
            select(models.Dish, models.Restaurant.is_open)
            .join(models.Restaurant, models.Restaurant.id == models.Dish.restaurant_id)
            .where(models.Dish.id.in_([line.dish_id for line in self.before.lines]))
        )
        rows = await self.session.execute(stmt)
        return [Offer(entities.Dish.model_validate(dish), is_open) for dish, is_open in rows]

    async def servings(self) -> list[Serving]:
        return [Serving(await self.eater(), tuple(await self.offers()))]

    async def close(self) -> None:
        """Keep the ordered cart as it is. The user's next dish starts a new one."""
        stmt = (
            update(models.Cart)
            .where(models.Cart.id == self.before.id, models.Cart.user_id == self.user_id)
            .values(status=CartStatus.ORDERED.value)
        )
        await self.session.execute(stmt)

    def part(self) -> GroupPart | None:
        return None

    async def put(self, approved: ApprovedItem) -> CartState:
        await self.items.put(self.before.id, approved)
        return await self._finish()

    async def remove(self, approved: ApprovedRemoval) -> CartState:
        await self.items.remove(self.before.id, approved)
        return await self._finish()

    async def _finish(self) -> CartState:
        after = await _state(self.session, self.before.id)
        # An empty cart belongs to no restaurant, so the next dish can come from anywhere.
        await self.session.execute(
            update(models.Cart)
            .where(models.Cart.id == after.id)
            .values(restaurant_id=after.restaurant_id)
        )
        return after


class CartRepo:
    def __init__(self, factory: async_sessionmaker[AsyncSession]) -> None:
        self.factory = factory

    async def get(self, user_id: UUID) -> CartState:
        """Return the active cart. The first call creates an empty one."""
        stmt = select(models.Cart.id).where(
            models.Cart.user_id == user_id, models.Cart.status == "active"
        )
        async with user_session(self.factory, user_id) as session:
            cart_id = await session.scalar(stmt) or await _open(session, user_id)
            return await _state(session, cart_id)

    @asynccontextmanager
    async def edit(self, user_id: UUID) -> AsyncIterator[CartEdit]:
        """Lock the cart for one change. An error undoes everything.

        Changes by the same user wait for each other, so two at once cannot both find an empty
        cart and fill it from two restaurants.
        """
        async with user_session(self.factory, user_id) as session:
            cart_id = await _open(session, user_id)
            yield CartEdit(session, user_id, await _state(session, cart_id))
