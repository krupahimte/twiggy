"""Ordering together. Each dish is checked against the rules of whoever is going to eat it."""

import secrets
from collections.abc import AsyncIterator, Iterable
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from time import monotonic
from uuid import UUID, uuid4

import structlog
from pydantic import JsonValue, SecretStr

from twiggy.domain.cart import MAX_QUANTITY, Eater
from twiggy.domain.catalog import Position, Slice
from twiggy.domain.errors import (
    CartItemNotFoundError,
    DishNotFoundError,
    GroupClosedError,
    GroupExpiredError,
    GroupFullError,
    GroupNotHostError,
    GuestNameRequiredError,
    ProfileRequiredError,
    QuantityTooHighError,
    RedisUnavailableError,
    RestaurantClosedError,
    ShareTokenInvalidError,
)
from twiggy.domain.group import Caller, GroupLine, GroupNews, GroupState, Participant, Totals
from twiggy.repositories.group_channel_repo import GroupChannelRepo
from twiggy.repositories.group_repo import GroupEdit, GroupRepo
from twiggy.repositories.profile_repo import ProfileRepo
from twiggy.services.catalog_service import CatalogService
from twiggy.services.confirmation_service import ConfirmationService
from twiggy.services.guardrail_service import Guard, GuardrailService
from twiggy.services.order_service import KEEP_ALIVE, LONGEST_STREAM, OrderService
from twiggy_schemas.catalog import DishResponse, MenuQuery
from twiggy_schemas.common import Model
from twiggy_schemas.enums import GroupStatus
from twiggy_schemas.events import (
    CartClosedEvent,
    ItemAddedEvent,
    ItemRemovedEvent,
    ItemUpdatedEvent,
    OrderPlacedEvent,
    ParticipantJoinedEvent,
)
from twiggy_schemas.group import (
    GroupInviteResponse,
    GroupItemChangeResponse,
    GroupItemResponse,
    GroupJoinRequest,
    GroupParticipantResponse,
    GroupResponse,
    GroupTotals,
)
from twiggy_schemas.order import OrderDetail, OrderPreviewResponse

OVER = {GroupStatus.EXPIRED, GroupStatus.ORDERED}
# How long the announcement of a change may follow the change itself.
LAST_NEWS = timedelta(seconds=2)

log = structlog.stdlib.get_logger(__name__)


def hash_share_token(raw: str) -> str:
    # The token is random, so a fast hash is enough, and it can be looked up.
    return sha256(raw.encode()).hexdigest()


def _new_token() -> str:
    return secrets.token_urlsafe(16)


def _totals(state: GroupState) -> GroupTotals:
    totals = Totals.of(state)
    return GroupTotals(
        totals_by_participant_paise=totals.own,
        shared_total_paise=totals.shared,
        grand_total_paise=totals.grand,
    )


def _item(line: GroupLine) -> GroupItemResponse:
    return GroupItemResponse.model_validate(line)


def _participant(one: Participant, viewer: Participant | None = None) -> GroupParticipantResponse:
    """Describe someone to a viewer, or to everyone. Allergies are for the host, if at all."""
    told = viewer is not None and (viewer.id == one.id or (viewer.is_host and one.shares_allergens))
    return GroupParticipantResponse(
        id=one.id,
        name=one.name,
        is_host=one.is_host,
        diet=one.eater.diet,
        # Null and not empty: an empty list would claim that there are none.
        allergens=sorted(one.eater.allergens) if told else None,
        left_at=one.left_at,
    )


def _changed(state: GroupState, participant_id: UUID, dish_id: UUID) -> GroupItemChangeResponse:
    line = next(
        one
        for one in state.group_lines
        if (one.participant_id, one.dish_id) == (participant_id, dish_id)
    )
    return GroupItemChangeResponse(item=_item(line), totals=_totals(state))


def _open(edit: GroupEdit) -> None:
    if edit.before.status is GroupStatus.EXPIRED:
        raise GroupExpiredError
    if edit.before.status is not GroupStatus.OPEN:
        raise GroupClosedError


def _host_only(edit: GroupEdit) -> None:
    if not edit.me.is_host:
        raise GroupNotHostError


class GroupService:
    def __init__(
        self,
        groups: GroupRepo,
        channel: GroupChannelRepo,
        profiles: ProfileRepo,
        catalog: CatalogService,
        guardrail: GuardrailService,
        confirmations: ConfirmationService,
        orders: OrderService,
        most: int,
        ttl: timedelta,
    ) -> None:
        self.groups = groups
        self.channel = channel
        self.profiles = profiles
        self.catalog = catalog
        self.guardrail = guardrail
        self.confirmations = confirmations
        self.orders = orders
        self.most = most
        self.ttl = ttl

    async def create(
        self, user_id: UUID, restaurant_id: UUID, max_participants: int
    ) -> tuple[SecretStr, GroupResponse]:
        """Open a group. The raw share token is in this answer only, and is not kept anywhere."""
        given: dict[str, JsonValue] = {
            "restaurant_id": str(restaurant_id),
            "max_participants": max_participants,
        }
        raw = _new_token()
        async with self.guardrail.watch(user_id, "start_group_order", given):
            eater = await self._eater(user_id)
            if eater is None:
                raise ProfileRequiredError
            restaurant = await self.catalog.restaurant(user_id, restaurant_id)
            if not restaurant.is_open:
                raise RestaurantClosedError({"restaurant_id": str(restaurant_id)})
            group_id, _ = await self.groups.create(
                user_id,
                uuid4(),
                restaurant_id,
                hash_share_token(raw),
                min(max_participants, self.most),
                self.ttl,
                eater,
            )
        return SecretStr(raw), await self.get(group_id, Caller(user_id=user_id))

    async def invite(self, token: str) -> GroupInviteResponse:
        """What a link shows to someone who has not joined: no names and no dishes."""
        group_id, host_id = await self._find(token)
        state, _ = await self.groups.get(group_id, Caller(user_id=host_id))
        if state.status is GroupStatus.EXPIRED:
            raise GroupExpiredError
        if state.status is not GroupStatus.OPEN:
            raise GroupClosedError
        return GroupInviteResponse(
            group_id=group_id,
            restaurant_summary=await self.catalog.restaurant(host_id, state.restaurant.id),
            participants_count=len(state.participants),
            expires_at=state.expires_at,
        )

    async def join(
        self, group_id: UUID, user_id: UUID | None, wanted: GroupJoinRequest
    ) -> tuple[Participant, datetime]:
        """Let someone in, and say until when the group lasts.

        A user who is in already just gets in again.
        """
        found, host_id = await self._find(wanted.share_token)
        if found != group_id:
            raise ShareTokenInvalidError
        eater = Eater(diet=wanted.diet, allergens=frozenset(wanted.allergens))
        if user_id is None and wanted.name is None:
            raise GuestNameRequiredError
        if user_id and (known := await self._eater(user_id)):
            # Signed in, they join as themselves. Whatever the form says can only add an allergy.
            eater = Eater(diet=known.diet, allergens=known.allergens | eater.allergens)
        new_id = uuid4()
        async with self.groups.join(group_id, host_id, new_id) as edit:
            _open(edit)
            if user_id and (me := edit.before.find(Caller(user_id=user_id))):
                return me, edit.before.expires_at
            if len(edit.before.participants) >= edit.before.max_participants:
                raise GroupFullError
            await edit.admit(new_id, user_id, wanted.name, eater, wanted.share_allergens_with_host)
            state = await edit.after()
        me = next(one for one in state.participants if one.id == new_id)
        await self._tell(
            group_id, "participant_joined", ParticipantJoinedEvent(participant=_participant(me))
        )
        return me, state.expires_at

    async def get(self, group_id: UUID, caller: Caller) -> GroupResponse:
        state, me = await self.groups.get(group_id, caller)
        return GroupResponse(
            **_totals(state).model_dump(),
            id=state.id,
            status=state.status,
            restaurant=state.restaurant,
            expires_at=state.expires_at,
            participants=[_participant(one, me) for one in state.participants],
            items=[_item(line) for line in state.group_lines],
            my_participant_id=me.id,
            max_participants=state.max_participants,
        )

    async def menu(
        self, group_id: UUID, caller: Caller, query: MenuQuery, after: Position | None
    ) -> Slice[DishResponse]:
        """The menu of the group's restaurant. Guests may not read any other."""
        state, _ = await self.groups.get(group_id, caller)
        return await self.catalog.menu(state.restaurant.id, query, after)

    async def add_item(
        self, group_id: UUID, caller: Caller, dish_id: UUID, quantity: int, is_shared: bool
    ) -> GroupItemChangeResponse:
        """Add a dish for the caller, or more of one they already have."""
        given: dict[str, JsonValue] = {
            "group_id": str(group_id),
            "dish_id": str(dish_id),
            "quantity": quantity,
            "is_shared": is_shared,
        }
        async with (
            self.guardrail.watch(caller.user_id, "add_group_item", given) as guard,
            self.groups.edit(group_id, caller) as edit,
        ):
            _open(edit)
            if is_shared:
                # Everyone pays for it, so not everyone may decide it.
                _host_only(edit)
            mine = [
                line
                for line in edit.before.group_lines
                if (line.participant_id, line.dish_id) == (edit.me.id, dish_id)
            ]
            quantity += sum(line.quantity for line in mine)
            is_shared = is_shared or any(line.is_shared for line in mine)
            state = await self._put(edit, guard, edit.me, dish_id, quantity, is_shared, new=True)
            change = _changed(state, edit.me.id, dish_id)
        await self._tell(group_id, "item_added", ItemAddedEvent(**dict(change)))
        return change

    async def change_item(
        self,
        group_id: UUID,
        caller: Caller,
        item_id: UUID,
        quantity: int | None,
        is_shared: bool | None,
    ) -> GroupItemChangeResponse:
        given: dict[str, JsonValue] = {
            "group_id": str(group_id),
            "item_id": str(item_id),
            "quantity": quantity,
            "is_shared": is_shared,
        }
        async with (
            self.guardrail.watch(caller.user_id, "update_group_item", given) as guard,
            self.groups.edit(group_id, caller) as edit,
        ):
            _open(edit)
            line = self._line(edit, item_id)
            if is_shared is not None:
                _host_only(edit)
            owner = next(one for one in edit.before.participants if one.id == line.participant_id)
            state = await self._put(
                edit,
                guard,
                owner,
                line.dish_id,
                line.quantity if quantity is None else quantity,
                line.is_shared if is_shared is None else is_shared,
            )
            change = _changed(state, owner.id, line.dish_id)
        await self._tell(group_id, "item_updated", ItemUpdatedEvent(**dict(change)))
        return change

    async def remove_item(self, group_id: UUID, caller: Caller, item_id: UUID) -> GroupTotals:
        given: dict[str, JsonValue] = {"group_id": str(group_id), "item_id": str(item_id)}
        async with (
            self.guardrail.watch(caller.user_id, "remove_group_item", given) as guard,
            self.groups.edit(group_id, caller) as edit,
        ):
            # A dish can sell out after the host closed the group. Without this, nobody could take
            # it out any more, and the others would never get their food.
            if not (edit.me.is_host and edit.before.status is GroupStatus.CLOSED):
                _open(edit)
            self._line(edit, item_id)
            totals = _totals(await edit.remove(guard.removal([item_id])))
        await self._tell(group_id, "item_removed", ItemRemovedEvent(item_id=item_id, totals=totals))
        return totals

    async def close(self, group_id: UUID, caller: Caller) -> GroupResponse:
        """Freeze the cart. Closing it again changes nothing."""
        async with self.groups.edit(group_id, caller) as edit:
            _host_only(edit)
            closing = edit.before.status is not GroupStatus.CLOSED
            if closing:
                _open(edit)
                state = await edit.finish(GroupStatus.CLOSED)
        if closing:
            await self._tell(group_id, "cart_closed", CartClosedEvent(at=state.updated_at))
        return await self.get(group_id, caller)

    async def revoke_link(self, group_id: UUID, caller: Caller) -> None:
        """Make the link useless. Those who have joined stay in the group."""
        async with self.groups.edit(group_id, caller) as edit:
            _host_only(edit)
            # Nobody knows the token behind this hash.
            await edit.replace_share_token(hash_share_token(_new_token()))

    async def preview(self, group_id: UUID, user_id: UUID) -> OrderPreviewResponse:
        return await self.confirmations.preview(user_id, group_id=group_id)

    async def place(
        self,
        group_id: UUID,
        user_id: UUID,
        confirmation_id: UUID,
        budget_confirmed: bool,
        key: str,
    ) -> OrderDetail:
        _, me = await self.groups.get(group_id, Caller(user_id=user_id))
        if not me.is_host:
            # Without this they would only hear that the preview is unknown.
            raise GroupNotHostError
        order = await self.orders.place(user_id, confirmation_id, budget_confirmed, key, group_id)
        await self._tell(
            group_id, "order_placed", OrderPlacedEvent(order_id=order.id, at=order.placed_at)
        )
        return order

    async def follow(self, group_id: UUID, caller: Caller) -> AsyncIterator[GroupNews | None]:
        """Yield what changes, and None at the start and whenever nothing did for a while.

        The first None says that nothing is missed from now on. Whoever reads the group after it
        therefore knows everything.
        """
        started = monotonic()
        async with self.channel.listen(group_id) as news:
            yield None
            while monotonic() - started < LONGEST_STREAM.total_seconds():
                found = await news(KEEP_ALIVE)
                yield found
                if found is None and not await self.is_running(group_id, caller):
                    # It ended just now, and what ended it may still be on its way.
                    while last := await news(LAST_NEWS):
                        yield last
                    return
                if found and found.event == "order_placed":
                    return

    async def is_running(self, group_id: UUID, caller: Caller) -> bool:
        """Whether anything can still happen in this group."""
        state, _ = await self.groups.get(group_id, caller)
        return state.status not in OVER

    async def expire(self) -> int:
        """End all groups whose time is up."""
        ended = await self.groups.expire()
        for group_id in ended:
            await self._tell(group_id, "cart_closed", CartClosedEvent(at=datetime.now(UTC)))
        return len(ended)

    async def _eater(self, user_id: UUID) -> Eater | None:
        profile = await self.profiles.get(user_id)
        if profile is None:
            return None
        return Eater(diet=profile.diet, allergens=frozenset(profile.allergens))

    async def _find(self, token: str) -> tuple[UUID, UUID]:
        found = await self.groups.by_share_token(hash_share_token(token))
        if found is None:
            raise ShareTokenInvalidError
        return found

    def _line(self, edit: GroupEdit, item_id: UUID) -> GroupLine:
        """Find a dish that the caller may change: their own, or any if they are the host."""
        for line in edit.before.group_lines:
            if line.id == item_id:
                if line.participant_id != edit.me.id:
                    _host_only(edit)
                return line
        raise CartItemNotFoundError

    async def _put(
        self,
        edit: GroupEdit,
        guard: Guard,
        owner: Participant,
        dish_id: UUID,
        quantity: int,
        is_shared: bool,
        new: bool = False,
    ) -> GroupState:
        offer = await edit.offer(dish_id)
        if offer is None:
            raise DishNotFoundError
        eaters: Iterable[Participant] = edit.before.participants if is_shared else [owner]
        approved = guard.group_item(owner, eaters, edit.me, offer, edit.before, quantity, is_shared)
        if quantity > MAX_QUANTITY:
            raise QuantityTooHighError
        return await (edit.add(approved) if new else edit.change(approved))

    async def _tell(self, group_id: UUID, event: str, data: Model) -> None:
        """Tell everyone after Postgres was changed. The change stands either way."""
        try:
            news = GroupNews(event=event, data=data.model_dump_json())
            await self.channel.publish(group_id, news)
        except RedisUnavailableError:
            log.warning("group_news_lost", group_id=str(group_id), news=event, exc_info=True)
