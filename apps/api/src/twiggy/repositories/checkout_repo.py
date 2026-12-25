"""Everything a preview or an order reads and writes, in one transaction."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from twiggy.db import models
from twiggy.db.session import user_session
from twiggy.domain.order import Home
from twiggy.repositories.cart_repo import CartEdit, lock_active
from twiggy.repositories.confirmation_repo import ConfirmationRepo
from twiggy_schemas.catalog import RestaurantRef


class Checkout:
    def __init__(self, session: AsyncSession, user_id: UUID) -> None:
        self.session = session
        self.user_id = user_id
        self.confirmations = ConfirmationRepo(session, user_id)

    async def cart(self) -> CartEdit | None:
        """Lock the active cart, or return None if there is none."""
        return await lock_active(self.session, self.user_id)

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
    def __init__(self, factory: async_sessionmaker[AsyncSession]) -> None:
        self.factory = factory

    @asynccontextmanager
    async def start(self, user_id: UUID) -> AsyncIterator[Checkout]:
        """Open the transaction. An error undoes everything."""
        async with user_session(self.factory, user_id) as session:
            yield Checkout(session, user_id)
