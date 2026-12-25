"""Accounts. The table has no row-level security, because login runs before the user is known."""

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from twiggy.db import models
from twiggy_schemas.entities import User


class UserRepo:
    """Each call is its own short transaction, so no connection is held during a slow hash."""

    def __init__(self, factory: async_sessionmaker[AsyncSession]) -> None:
        self.factory = factory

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
        async with self.factory.begin() as session:
            row = await session.scalar(stmt)
        return None if row is None else User.model_validate(row)
