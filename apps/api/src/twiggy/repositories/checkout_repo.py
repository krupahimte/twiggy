"""Everything a preview or an order reads and writes, in one transaction."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Protocol
from uuid import UUID

from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from twiggy.db import models
from twiggy.db.session import user_session
from twiggy.domain.cart import CartState, Serving
from twiggy.domain.errors import GroupClosedError, GroupExpiredError, GroupNotHostError
from twiggy.domain.group import Caller
from twiggy.domain.order import GroupPart, Home
from twiggy.repositories.cart_repo import lock_active
from twiggy.repositories.confirmation_repo import ConfirmationRepo
from twiggy.repositories.group_repo import lock_group
from twiggy.repositories.order_repo import OrderRows
from twiggy_schemas.catalog import RestaurantRef
from twiggy_schemas.enums import GroupStatus


class Basket(Protocol):
    """A locked cart, of one person or of a group."""

    @property
    def before(self) -> CartState: ...

    async def servings(self) -> list[Serving]: ...

    async def close(self) -> None:
        """Mark it as ordered."""

    def part(self) -> GroupPart | None: ...


class Checkout:
    def __init__(self, session: AsyncSession, user_id: UUID, field_key: SecretStr) -> None:
        self.session = session
        self.user_id = user_id
        self.confirmations = ConfirmationRepo(session, user_id)
        self.orders = OrderRows(session, user_id, field_key)

    async def basket(self, group_id: UUID | None) -> Basket | None:
        """Lock what is being ordered: the user's active cart, if there is one, or a group's."""
        if group_id is None:
            return await lock_active(self.session, self.user_id)
        group = await lock_group(self.session, group_id, Caller(user_id=self.user_id))
        if not group.me.is_host:
            raise GroupNotHostError
        if group.before.status is GroupStatus.EXPIRED:
            raise GroupExpiredError
        if group.before.status is GroupStatus.ORDERED:
            raise GroupClosedError
        return group

    async def restaurant(self, restaurant_id: UUID) -> tuple[RestaurantRef, float, float]:
        """Return the restaurant with its latitude and longitude."""
        row = await self.session.get_one(models.Restaurant, restaurant_id)
        return RestaurantRef.model_validate(row), float(row.lat), float(row.lng)

    async def home(self) -> Home:
        """Read where this user lives. The profile must exist."""
        stmt = select(models.Profile.address_enc, models.Profile.lat, models.Profile.lng).where(
            models.Profile.user_id == self.user_id
        )
        address, lat, lng = (await self.session.execute(stmt)).one()
        return Home(
            address_enc=address,
            lat=None if lat is None else float(lat),
            lng=None if lng is None else float(lng),
        )


class CheckoutRepo:
    def __init__(self, factory: async_sessionmaker[AsyncSession], field_key: SecretStr) -> None:
        self.factory = factory
        self.field_key = field_key

    @asynccontextmanager
    async def start(self, user_id: UUID) -> AsyncIterator[Checkout]:
        """Open the transaction. An error undoes everything."""
        async with user_session(self.factory, user_id) as session:
            yield Checkout(session, user_id, self.field_key)
