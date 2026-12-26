"""Profiles. Every query names the user, and row-level security checks it again."""

from collections.abc import Mapping
from typing import Any
from uuid import UUID

from pydantic import SecretStr
from sqlalchemy import func, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from twiggy.db import models
from twiggy.db.session import user_session
from twiggy.repositories.participant_repo import follow_profile
from twiggy_schemas.entities import Profile


class ProfileRepo:
    def __init__(self, factory: async_sessionmaker[AsyncSession], field_key: SecretStr) -> None:
        self.factory = factory
        self.field_key = field_key

    async def get(self, user_id: UUID) -> Profile | None:
        """Return the profile, or None if this user has not filled one in."""
        async with user_session(self.factory, user_id) as session:
            row = await session.get(models.Profile, user_id)
            return None if row is None else Profile.model_validate(row)

    async def update(self, user_id: UUID, changes: Mapping[str, Any]) -> Profile | None:
        """Change the given fields, or return None if there is no profile yet."""
        if not changes:
            return await self.get(user_id)
        stmt = (
            update(models.Profile)
            .where(models.Profile.user_id == user_id)
            .values(self._columns(changes))
            .returning(models.Profile)
        )
        async with user_session(self.factory, user_id) as session:
            row = await session.scalar(stmt)
            if row is None:
                return None
            await follow_profile(session, row)
            return Profile.model_validate(row)

    async def save(self, user_id: UUID, changes: Mapping[str, Any]) -> Profile:
        """Create the profile, or change the given fields if it exists."""
        columns = self._columns(changes)
        stmt = (
            insert(models.Profile)
            .values(user_id=user_id, **columns)
            .on_conflict_do_update(index_elements=["user_id"], set_=columns)
            .returning(models.Profile)
        )
        async with user_session(self.factory, user_id) as session:
            row = (await session.scalars(stmt)).one()
            await follow_profile(session, row)
            return Profile.model_validate(row)

    def _columns(self, changes: Mapping[str, Any]) -> dict[str, Any]:
        """Replace the address by an expression that makes Postgres encrypt it."""
        columns = dict(changes)
        if "address" in columns:
            columns["address_enc"] = func.pgp_sym_encrypt(
                columns.pop("address"), self.field_key.get_secret_value(), "cipher-algo=aes256"
            )
        return columns
