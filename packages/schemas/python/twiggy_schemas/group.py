"""Group ordering."""

from typing import Annotated
from uuid import UUID

from pydantic import Field
from pydantic.json_schema import SkipJsonSchema

from twiggy_schemas.catalog import RestaurantRef, RestaurantSummary
from twiggy_schemas.common import (
    Allergen,
    Diet,
    Flag,
    Model,
    Name,
    Paise,
    PatchRequest,
    Quantity,
    Request,
    Timestamp,
)
from twiggy_schemas.enums import GroupStatus

GroupSize = Annotated[int, Field(strict=True, ge=2, le=10)]


class GroupCreateRequest(Request):
    restaurant_id: UUID
    max_participants: GroupSize = 10


class GroupCreatedResponse(Model):
    """The share token appears only inside `share_url`."""

    id: UUID
    share_url: str = Field(repr=False)
    expires_at: Timestamp
    max_participants: int
    host_participant_id: UUID


class GroupParticipantResponse(Model):
    """`allergens` is null when the participant chose not to share them. It is never emptied
    instead, because an empty list means "no allergies".

    Inferred: null for `allergens`, and `left_at`.
    """

    id: UUID
    name: str
    is_host: bool
    diet: Diet
    allergens: list[Allergen] | None
    left_at: Timestamp | None


class GroupItemResponse(Model):
    """`price_paise` is the price of one.

    Inferred: every field except is_shared.
    """

    id: UUID
    participant_id: UUID
    dish_id: UUID
    dish_name: str
    quantity: Quantity
    price_paise: Paise
    is_shared: bool


class GroupTotals(Model):
    """Inferred: grouping the three totals under one name for item changes."""

    totals_by_participant_paise: dict[UUID, Paise]
    shared_total_paise: Paise
    grand_total_paise: Paise


class GroupResponse(GroupTotals):
    """Full group state.

    Inferred: `restaurant` holds only the id and name.
    """

    id: UUID
    status: GroupStatus
    restaurant: RestaurantRef
    expires_at: Timestamp
    participants: list[GroupParticipantResponse]
    items: list[GroupItemResponse]
    # Which participant is asking, so that a page can tell "you" from the others.
    my_participant_id: UUID
    max_participants: int


class GroupInviteResponse(Model):
    """What a share link shows before joining. Names and items stay hidden."""

    # Needed to join, which names the group.
    group_id: UUID
    restaurant_summary: RestaurantSummary
    participants_count: int
    expires_at: Timestamp


class GroupJoinRequest(Request):
    """`name` may be left out only by a signed-in user, which the service checks.

    `allergens` is required, so leaving it out cannot pass for "no allergies".
    """

    share_token: str = Field(min_length=1, max_length=128, repr=False)
    name: Name | None = None
    diet: Diet
    allergens: list[Allergen]
    share_allergens_with_host: Flag = True


class GroupJoinResponse(Model):
    participant_id: UUID
    is_guest: bool


class GroupItemAddRequest(Request):
    dish_id: UUID
    quantity: Quantity
    is_shared: Flag = False


class GroupItemPatchRequest(PatchRequest):
    quantity: Quantity | SkipJsonSchema[None] = None
    is_shared: Flag | SkipJsonSchema[None] = None


class GroupItemChangeResponse(Model):
    """Returned after adding or changing an item.

    Inferred: the names `item` and `totals`, and using the same shape for changes.
    """

    item: GroupItemResponse
    totals: GroupTotals
