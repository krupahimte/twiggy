"""Profiles. Every query names the user, and row-level security checks it again."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from twiggy.db import models
from twiggy.db.session import user_session
from twiggy_schemas.entities import Profile


class ProfileRepo:
    def __init__(self, factory: async_sessionmaker[AsyncSession]) -> None:
        self.factory = factory

    async def get(self, user_id: UUID) -> Profile | None:
        """Return the profile, or None if this user has not filled one in."""
        async with user_session(self.factory, user_id) as session:
            row = await session.get(models.Profile, user_id)
            return None if row is None else Profile.model_validate(row)
