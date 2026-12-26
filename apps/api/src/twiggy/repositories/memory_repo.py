"""What Genie remembers. Every query names the user, and row-level security checks it again."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import delete, exists, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from twiggy.db import models
from twiggy.db.session import user_session
from twiggy.domain.memory import PastOrder
from twiggy_schemas.enums import OrderStatus


class MemoryRepo:
    def __init__(self, factory: async_sessionmaker[AsyncSession]) -> None:
        self.factory = factory

    async def past_order(self, user_id: UUID, order_id: UUID) -> PastOrder | None:
        """Read a delivered order, unless it is remembered already.

        None for a group's order too: it says what others like.
        """
        known = exists().where(
            models.MemoryEmbedding.user_id == user_id, models.MemoryEmbedding.order_id == order_id
        )
        stmt = (
            select(models.Order, models.Restaurant)
            .join(models.Restaurant, models.Restaurant.id == models.Order.restaurant_id)
            .where(
                models.Order.id == order_id,
                models.Order.user_id == user_id,
                models.Order.status == OrderStatus.DELIVERED.value,
                models.Order.group_id.is_(None),
                ~known,
            )
        )
        items = (
            select(models.OrderItem.dish_name, models.OrderItem.quantity)
            .where(models.OrderItem.order_id == order_id)
            .order_by(models.OrderItem.id)
        )
        async with user_session(self.factory, user_id) as session:
            found = (await session.execute(stmt)).one_or_none()
            if found is None:
                return None
            order, restaurant = found
            return PastOrder(
                restaurant=restaurant.name,
                cuisine=restaurant.cuisine,
                city=restaurant.city,
                dishes=tuple((name, quantity) for name, quantity in await session.execute(items)),
                total_paise=order.total_paise,
                placed_at=order.placed_at,
            )

    async def add(
        self, user_id: UUID, order_id: UUID, summary: str, embedding: Sequence[float]
    ) -> None:
        async with user_session(self.factory, user_id) as session:
            session.add(
                models.MemoryEmbedding(
                    user_id=user_id, order_id=order_id, summary=summary, embedding=list(embedding)
                )
            )

    async def has_any(self, user_id: UUID) -> bool:
        stmt = select(models.MemoryEmbedding.id).where(models.MemoryEmbedding.user_id == user_id)
        async with user_session(self.factory, user_id) as session:
            return await session.scalar(stmt.limit(1)) is not None

    async def nearest(self, user_id: UUID, embedding: Sequence[float], limit: int) -> list[str]:
        """Return the summaries closest in meaning, best first.

        Compares all of this user's rows, which are few. The index on the vectors covers everyone's
        rows: it picks the closest of those first and drops other people's afterwards, so it can
        leave nothing at all. A materialized query keeps Postgres from using it here.
        """
        mine = (
            select(
                models.MemoryEmbedding.summary,
                models.MemoryEmbedding.created_at,
                models.MemoryEmbedding.embedding,
            )
            .where(models.MemoryEmbedding.user_id == user_id)
            .cte("mine")
            .prefix_with("MATERIALIZED", dialect="postgresql")
        )
        distance = mine.c.embedding.op("<=>")(list(embedding))
        stmt = select(mine.c.summary).order_by(distance, mine.c.created_at.desc()).limit(limit)
        async with user_session(self.factory, user_id) as session:
            return list(await session.scalars(stmt))

    async def purge(self, user_id: UUID) -> int:
        """Forget everything about this user, and return how much that was."""
        stmt = (
            delete(models.MemoryEmbedding)
            .where(models.MemoryEmbedding.user_id == user_id)
            .returning(models.MemoryEmbedding.id)
        )
        async with user_session(self.factory, user_id) as session:
            return len((await session.scalars(stmt)).all())
