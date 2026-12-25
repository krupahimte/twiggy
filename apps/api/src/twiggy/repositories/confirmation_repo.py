"""Confirmations in Postgres: the lasting record of what was agreed to, and whether it was used.

Works inside the caller's transaction.
"""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy.db import models
from twiggy.domain.order import CONFIRMATION_TTL, Preview
from twiggy_schemas import entities
from twiggy_schemas.enums import ConfirmationScope


class ConfirmationRepo:
    def __init__(self, session: AsyncSession, user_id: UUID) -> None:
        self.session = session
        self.user_id = user_id

    async def open(self, preview: Preview) -> entities.Confirmation:
        """Return the open confirmation for this exact snapshot, or create one.

        The caller must hold the cart's lock, or two calls could each create one.
        """
        latest = await self.session.scalar(
            select(models.Confirmation)
            .where(
                models.Confirmation.user_id == self.user_id,
                models.Confirmation.scope == ConfirmationScope.SOLO.value,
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
            scope=ConfirmationScope.SOLO.value,
            cart_snapshot=preview.model_dump(mode="json"),
            expires_at=func.now() + CONFIRMATION_TTL,
        )
        self.session.add(row)
        await self.session.flush()
        await self.session.refresh(row)
        return entities.Confirmation.model_validate(row)
