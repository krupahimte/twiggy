"""Confirmations in Postgres: the lasting record of what was agreed to, and whether it was used.

Works inside the caller's transaction.
"""

from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy.db import models
from twiggy.domain.order import CONFIRMATION_TTL, LockedConfirmation, Preview
from twiggy_schemas import entities
from twiggy_schemas.enums import ConfirmationScope


class ConfirmationRepo:
    def __init__(self, session: AsyncSession, user_id: UUID) -> None:
        self.session = session
        self.user_id = user_id

    async def open(self, preview: Preview, group_id: UUID | None) -> entities.Confirmation:
        """Return the open confirmation for this exact snapshot, or create one.

        The caller must hold the cart's lock, or two calls could each create one.
        """
        scope = ConfirmationScope.GROUP if group_id else ConfirmationScope.SOLO
        latest = await self.session.scalar(
            select(models.Confirmation)
            .where(
                models.Confirmation.user_id == self.user_id,
                models.Confirmation.scope == scope.value,
                models.Confirmation.group_id.is_not_distinct_from(group_id),
                models.Confirmation.consumed_at.is_(None),
                models.Confirmation.expires_at > func.now(),
            )
            .order_by(models.Confirmation.created_at.desc())
            .limit(1)
        )
        if latest:
            stored = Preview.model_validate(latest.cart_snapshot)
            if stored.snapshot == preview.snapshot:
                return entities.Confirmation.model_validate(latest)
        row = models.Confirmation(
            user_id=self.user_id,
            scope=scope.value,
            group_id=group_id,
            cart_snapshot=preview.model_dump(mode="json"),
            expires_at=func.now() + CONFIRMATION_TTL,
        )
        self.session.add(row)
        await self.session.flush()
        await self.session.refresh(row)
        return entities.Confirmation.model_validate(row)

    async def lock(self, confirmation_id: UUID) -> LockedConfirmation | None:
        """Read a confirmation and make everyone else wait for it until this transaction ends."""
        stmt = (
            select(models.Confirmation)
            .where(
                models.Confirmation.id == confirmation_id,
                models.Confirmation.user_id == self.user_id,
            )
            .with_for_update()
        )
        row = await self.session.scalar(stmt)
        if row is None:
            return None
        # A query of its own: the one above may read the clock before it waits for the lock.
        now = (await self.session.scalars(select(func.clock_timestamp()))).one()
        return LockedConfirmation(entities.Confirmation.model_validate(row), row.expires_at <= now)

    async def consume(self, confirmation_id: UUID) -> None:
        stmt = (
            update(models.Confirmation)
            .where(models.Confirmation.id == confirmation_id)
            .values(consumed_at=func.now())
        )
        await self.session.execute(stmt)
