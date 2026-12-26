"""Who is in a group. Works inside the caller's transaction, under row-level security."""

from uuid import UUID

from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy.db import models
from twiggy.domain.cart import Eater
from twiggy.domain.group import Participant


def _name(row: models.GroupParticipant, place: int) -> str:
    # An account has only an email, which is nobody else's business.
    return row.guest_name or ("Host" if row.is_host else f"Friend {place}")


class ParticipantRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def active(self, group_id: UUID) -> list[Participant]:
        """List everyone who has not left, in the order they joined."""
        rows = await self.session.scalars(
            select(models.GroupParticipant)
            .where(
                models.GroupParticipant.group_cart_id == group_id,
                models.GroupParticipant.left_at.is_(None),
            )
            .order_by(models.GroupParticipant.joined_at, models.GroupParticipant.id)
        )
        return [
            Participant(
                id=row.id,
                user_id=row.user_id,
                name=_name(row, place),
                is_host=row.is_host,
                eater=Eater(diet=row.diet, allergens=row.allergens),
                shares_allergens=row.share_allergens_with_host,
                left_at=row.left_at,
            )
            for place, row in enumerate(rows, 1)
        ]

    async def add(
        self,
        group_id: UUID,
        participant_id: UUID,
        user_id: UUID | None,
        name: str | None,
        eater: Eater,
        shares_allergens: bool,
        is_host: bool = False,
    ) -> None:
        """Add someone. The session must act for this participant."""
        await self.session.execute(
            insert(models.GroupParticipant).values(
                id=participant_id,
                group_cart_id=group_id,
                user_id=user_id,
                guest_name=name,
                diet=eater.diet.value,
                allergens=sorted(allergen.value for allergen in eater.allergens),
                share_allergens_with_host=shares_allergens,
                is_host=is_host,
            )
        )


async def follow_profile(session: AsyncSession, profile: models.Profile) -> None:
    """Apply a changed profile to the groups this user is in, or a new allergy would not count."""
    running = select(models.GroupCart.id).where(models.GroupCart.status.in_(["open", "closed"]))
    await session.execute(
        update(models.GroupParticipant)
        .where(
            models.GroupParticipant.user_id == profile.user_id,
            models.GroupParticipant.group_cart_id.in_(running),
        )
        .values(diet=profile.diet, allergens=profile.allergens)
    )
