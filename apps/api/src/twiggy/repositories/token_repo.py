"""Access tokens. The table has no row-level security, because a token is what identifies the user.

So every query here must name either the token's hash or the user.
"""

from uuid import UUID

from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from twiggy.db import models
from twiggy.db.session import transaction
from twiggy_schemas.entities import Token


class TokenRepo:
    def __init__(self, factory: async_sessionmaker[AsyncSession]) -> None:
        self.factory = factory

    async def by_hash(self, token_hash: str) -> Token | None:
        """Find a token, revoked or not, unless its account was deleted."""
        stmt = (
            select(models.Token)
            .join(models.User, models.User.id == models.Token.user_id)
            .where(models.Token.token_hash == token_hash, models.User.deleted_at.is_(None))
        )
        async with transaction(self.factory) as session:
            row = await session.scalar(stmt)
        return None if row is None else Token.model_validate(row)

    async def mark_used(self, token_hash: str) -> None:
        stmt = (
            update(models.Token)
            .where(models.Token.token_hash == token_hash)
            .values(last_used_at=func.now())
        )
        async with transaction(self.factory) as session:
            await session.execute(stmt)

    async def add(self, user_id: UUID, label: str, token_hash: str) -> Token | None:
        """Store a token, or return None if this user has an active one with this label."""
        stmt = (
            insert(models.Token)
            .values(user_id=user_id, label=label, token_hash=token_hash)
            .on_conflict_do_nothing(
                index_elements=["user_id", "label"], index_where=text("revoked_at IS NULL")
            )
            .returning(models.Token)
        )
        async with transaction(self.factory) as session:
            row = await session.scalar(stmt)
        return None if row is None else Token.model_validate(row)

    async def active(self, user_id: UUID) -> list[Token]:
        """List this user's tokens that still work, newest first."""
        stmt = (
            select(models.Token)
            .where(models.Token.user_id == user_id, models.Token.revoked_at.is_(None))
            .order_by(models.Token.created_at.desc(), models.Token.id.desc())
        )
        async with transaction(self.factory) as session:
            rows = await session.scalars(stmt)
            return [Token.model_validate(row) for row in rows]

    async def revoke(self, user_id: UUID, token_id: UUID) -> bool:
        """Revoke this user's token. False if they have no such active token."""
        stmt = (
            update(models.Token)
            .where(
                models.Token.id == token_id,
                models.Token.user_id == user_id,
                models.Token.revoked_at.is_(None),
            )
            .values(revoked_at=text("now()"))
            .returning(models.Token.id)
        )
        async with transaction(self.factory) as session:
            return await session.scalar(stmt) is not None
