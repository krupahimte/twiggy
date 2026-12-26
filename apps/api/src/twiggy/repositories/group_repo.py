"""Groups. Row-level security shows a group to its members only, and checks every write."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import func, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from twiggy.db import models
from twiggy.db.session import member_session, transaction
from twiggy.domain.cart import ApprovedRemoval, Eater, Offer, Serving
from twiggy.domain.errors import GroupNotFoundError
from twiggy.domain.group import ApprovedGroupItem, Caller, GroupState, Participant, Totals
from twiggy.domain.order import GroupPart
from twiggy.repositories.group_item_repo import GroupItemRepo
from twiggy.repositories.participant_repo import ParticipantRepo
from twiggy_schemas import entities
from twiggy_schemas.catalog import RestaurantRef
from twiggy_schemas.enums import GroupStatus


async def _state(session: AsyncSession, group_id: UUID) -> GroupState | None:
    """Read a whole group, or None if there is none or the caller is not part of it."""
    stmt = (
        select(
            models.GroupCart,
            models.Restaurant.name,
            # By the clock of the database. The sweeper only comes round every few minutes.
            models.GroupCart.expires_at <= func.clock_timestamp(),
        )
        .join(models.Restaurant, models.Restaurant.id == models.GroupCart.restaurant_id)
        .where(models.GroupCart.id == group_id)
        .execution_options(populate_existing=True)
    )
    found = (await session.execute(stmt)).one_or_none()
    if found is None:
        return None
    row, restaurant_name, over = found
    status = GroupStatus(row.status)
    lines = await GroupItemRepo(session).lines(group_id)
    return GroupState(
        id=row.id,
        updated_at=row.updated_at,
        lines=lines,
        host_user_id=row.host_user_id,
        restaurant=RestaurantRef(id=row.restaurant_id, name=restaurant_name),
        status=GroupStatus.EXPIRED if over and status is GroupStatus.OPEN else status,
        max_participants=row.max_participants,
        expires_at=row.expires_at,
        participants=await ParticipantRepo(session).active(group_id),
        group_lines=lines,
    )


async def lock_group(session: AsyncSession, group_id: UUID, viewer: Caller) -> "GroupEdit":
    """Make every other change to this group wait until this transaction ends."""
    # Not a lock on the row: only the host may lock that, and guests change the cart too.
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"group:{group_id}"},
    )
    state = await _state(session, group_id)
    me = state.find(viewer) if state else None
    if state is None or me is None:
        raise GroupNotFoundError
    return GroupEdit(session, state, me)


class GroupEdit:
    """One change to a locked group. What it read stays true until the change is saved."""

    def __init__(self, session: AsyncSession, before: GroupState, me: Participant) -> None:
        self.session = session
        self.before = before
        self.me = me
        self.items = GroupItemRepo(session)

    async def offer(self, dish_id: UUID) -> Offer | None:
        return (await self._offers([dish_id])).get(dish_id)

    async def servings(self) -> list[Serving]:
        """Everyone with their own dishes and the shared ones, which all are going to eat."""
        offers = await self._offers([line.dish_id for line in self.before.lines])
        return [
            Serving(
                one.eater,
                tuple(
                    offers[line.dish_id]
                    for line in self.before.group_lines
                    if line.is_shared or line.participant_id == one.id
                ),
                one.seen_by(self.me),
            )
            for one in self.before.participants
        ]

    async def _offers(self, dish_ids: list[UUID]) -> dict[UUID, Offer]:
        """Read dishes from their table, because a cached menu can be a minute old."""
        stmt = (
            select(models.Dish, models.Restaurant.is_open)
            .join(models.Restaurant, models.Restaurant.id == models.Dish.restaurant_id)
            .where(models.Dish.id.in_(dish_ids))
        )
        rows = await self.session.execute(stmt)
        return {
            dish.id: Offer(entities.Dish.model_validate(dish), is_open) for dish, is_open in rows
        }

    async def add(self, approved: ApprovedGroupItem) -> GroupState:
        await self.items.add(self.before.id, approved)
        return await self.after()

    async def change(self, approved: ApprovedGroupItem) -> GroupState:
        await self.items.change(self.before.id, approved)
        return await self.after()

    async def remove(self, approved: ApprovedRemoval) -> GroupState:
        await self.items.remove(self.before.id, approved)
        return await self.after()

    async def admit(
        self,
        participant_id: UUID,
        user_id: UUID | None,
        name: str | None,
        eater: Eater,
        shares_allergens: bool,
    ) -> None:
        await ParticipantRepo(self.session).add(
            self.before.id, participant_id, user_id, name, eater, shares_allergens
        )

    async def finish(self, status: GroupStatus) -> GroupState:
        """Freeze the cart. Row-level security lets only the host do this."""
        await self.session.execute(
            update(models.GroupCart)
            .where(models.GroupCart.id == self.before.id)
            .values(
                status=status.value,
                closed_at=func.coalesce(models.GroupCart.closed_at, func.now()),
            )
        )
        return await self.after()

    async def close(self) -> None:
        """The cart has become an order."""
        await self.finish(GroupStatus.ORDERED)

    async def replace_share_token(self, token_hash: str) -> None:
        await self.session.execute(
            update(models.GroupCart)
            .where(models.GroupCart.id == self.before.id)
            .values(share_token_hash=token_hash)
        )

    async def after(self) -> GroupState:
        state = await _state(self.session, self.before.id)
        assert state is not None
        return state

    def part(self) -> GroupPart:
        totals = Totals.of(self.before)
        shares = totals.shares()
        return GroupPart(
            self.before.id,
            {
                "participants": [
                    {
                        "id": str(one.id),
                        "name": one.name,
                        "is_host": one.is_host,
                        "items": [
                            {
                                "dish_id": str(line.dish_id),
                                "dish_name": line.dish_name,
                                "quantity": line.quantity,
                                "price_paise": line.price_paise,
                                "is_shared": line.is_shared,
                            }
                            for line in self.before.group_lines
                            if line.participant_id == one.id
                        ],
                        "own_total_paise": totals.own[one.id],
                        "shared_part_paise": shares[one.id],
                    }
                    for one in self.before.participants
                ],
                "shared_total_paise": totals.shared,
                "grand_total_paise": totals.grand,
            },
        )


class GroupRepo:
    def __init__(self, factory: async_sessionmaker[AsyncSession]) -> None:
        self.factory = factory

    async def create(
        self,
        host_user_id: UUID,
        participant_id: UUID,
        restaurant_id: UUID,
        token_hash: str,
        max_participants: int,
        ttl: timedelta,
        eater: Eater,
    ) -> tuple[UUID, datetime]:
        """Open a group with its host in it. Returns its ID and when it ends."""
        stmt = (
            insert(models.GroupCart)
            .values(
                host_user_id=host_user_id,
                restaurant_id=restaurant_id,
                share_token_hash=token_hash,
                max_participants=max_participants,
                expires_at=func.now() + ttl,
            )
            .returning(models.GroupCart.id, models.GroupCart.expires_at)
        )
        async with member_session(self.factory, host_user_id, participant_id) as session:
            group_id, expires_at = (await session.execute(stmt)).one()
            # Everyone sees what the host eats, but the host decides nothing about allergies here.
            await ParticipantRepo(session).add(
                group_id, participant_id, host_user_id, None, eater, True, is_host=True
            )
            return group_id, expires_at

    async def by_share_token(self, token_hash: str) -> tuple[UUID, UUID] | None:
        """Return the group's ID and its host's. Nobody else may look a group up like this."""
        stmt = text("SELECT id, host_user_id FROM group_by_share_token(:hash)")
        async with transaction(self.factory) as session:
            row = (await session.execute(stmt, {"hash": token_hash})).one_or_none()
        return None if row is None else (row.id, row.host_user_id)

    async def get(self, group_id: UUID, caller: Caller) -> tuple[GroupState, Participant]:
        async with member_session(self.factory, caller.user_id, caller.participant_id) as session:
            state = await _state(session, group_id)
        me = state.find(caller) if state else None
        if state is None or me is None:
            raise GroupNotFoundError
        return state, me

    @asynccontextmanager
    async def edit(self, group_id: UUID, caller: Caller) -> AsyncIterator[GroupEdit]:
        """Lock the group for one change by one of its members. An error undoes everything."""
        async with member_session(self.factory, caller.user_id, caller.participant_id) as session:
            yield await lock_group(session, group_id, caller)

    @asynccontextmanager
    async def join(
        self, group_id: UUID, host_user_id: UUID, participant_id: UUID
    ) -> AsyncIterator[GroupEdit]:
        """Lock the group to let someone in.

        A newcomer cannot see the group yet, and the number of places has to be counted. So this
        acts for the host, whose link it is, and for the newcomer, whose row it may write.
        """
        async with member_session(self.factory, host_user_id, participant_id) as session:
            yield await lock_group(session, group_id, Caller(user_id=host_user_id))

    async def expire(self) -> list[UUID]:
        """End all groups whose time is up, and return which."""
        async with transaction(self.factory) as session:
            return list(await session.scalars(text("SELECT expire_groups()")))
