"""Accounts. The table has no row-level security, because login runs before the user is known."""

from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from twiggy.db import models
from twiggy.db.session import transaction
from twiggy_schemas.entities import User


class UserRepo:
    """Each call is its own short transaction, so no connection is held during a slow hash."""

    def __init__(self, factory: async_sessionmaker[AsyncSession]) -> None:
        self.factory = factory

    async def by_email(self, email: str) -> User | None:
        """Find a live account. The column ignores case."""
        stmt = select(models.User).where(
            models.User.email == email, models.User.deleted_at.is_(None)
        )
        async with transaction(self.factory) as session:
            row = await session.scalar(stmt)
        return None if row is None else User.model_validate(row)

    async def by_id(self, user_id: UUID) -> User | None:
        """Find a live account."""
        stmt = select(models.User).where(
            models.User.id == user_id, models.User.deleted_at.is_(None)
        )
        async with transaction(self.factory) as session:
            row = await session.scalar(stmt)
        return None if row is None else User.model_validate(row)

    async def add(self, email: str, password_hash: str) -> User | None:
        """Create an account, or return None if a live one has this email."""
        stmt = (
            insert(models.User)
            .values(email=email, password_hash=password_hash)
            .on_conflict_do_nothing(
                index_elements=["email"], index_where=text("deleted_at IS NULL")
            )
            .returning(models.User)
        )
        async with transaction(self.factory) as session:
            row = await session.scalar(stmt)
        return None if row is None else User.model_validate(row)
