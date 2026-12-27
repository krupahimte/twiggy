"""A group order: one restaurant, several people, and each dish belongs to one of them."""

from dataclasses import dataclass
from datetime import timedelta
from time import time
from uuid import UUID

from pydantic import BaseModel, Field

from twiggy.domain.cart import CartLine, CartState, Diner, Eater
from twiggy_schemas.catalog import RestaurantRef
from twiggy_schemas.common import Model, Timestamp
from twiggy_schemas.enums import GroupStatus

# However long a group lasts, a guest is not remembered for longer.
LONGEST_GUEST = timedelta(hours=2)


@dataclass(frozen=True)
class Caller:
    """Who is asking: a signed-in user, a guest of this group, or someone who is both."""

    user_id: UUID | None = None
    participant_id: UUID | None = None


class Participant(Model):
    id: UUID
    user_id: UUID | None
    name: str
    is_host: bool
    eater: Eater
    shares_allergens: bool
    left_at: Timestamp | None

    def seen_by(self, viewer: "Participant") -> Diner:
        mine = self.id == viewer.id
        return Diner(self.id, self.name, mine, mine or self.shares_allergens)


class GroupLine(CartLine):
    participant_id: UUID
    is_shared: bool


class GroupState(CartState):
    """The cart of a group. `id` is the group's own."""

    host_user_id: UUID
    restaurant: RestaurantRef
    status: GroupStatus
    max_participants: int
    expires_at: Timestamp
    participants: list[Participant]
    group_lines: list[GroupLine]

    @property
    def restaurant_id(self) -> UUID:
        # Chosen at the start, so it holds for an empty cart as well.
        return self.restaurant.id

    def find(self, caller: Caller) -> Participant | None:
        """Return who the caller is in this group. An account counts more than a guest pass."""
        for wanted in (caller.user_id, caller.participant_id):
            for one in self.participants:
                if wanted and wanted in (one.user_id, one.id):
                    return one
        return None

    @property
    def host(self) -> Participant:
        return next(one for one in self.participants if one.is_host)


@dataclass(frozen=True)
class Totals:
    """Everyone pays for their own dishes, and all share the price of the shared ones."""

    own: dict[UUID, int]
    shared: int

    @classmethod
    def of(cls, state: GroupState) -> "Totals":
        own = dict.fromkeys((one.id for one in state.participants), 0)
        shared = 0
        for line in state.group_lines:
            if line.is_shared:
                shared += line.quantity * line.price_paise
            else:
                own[line.participant_id] += line.quantity * line.price_paise
        return cls(own, shared)

    @property
    def grand(self) -> int:
        return sum(self.own.values()) + self.shared

    def shares(self) -> dict[UUID, int]:
        """Split the shared part. What cannot be divided goes to those who joined first."""
        each, left = divmod(self.shared, len(self.own))
        return {one: each + (place < left) for place, one in enumerate(self.own)}


class GroupNews(BaseModel):
    """What everyone in the group gets. The data is an event's JSON."""

    event: str
    data: str
    # Seconds since 1970. Only for measuring, and not passed on.
    sent_at: float = Field(default_factory=time)


# As for a cart: only the guardrail service may create one, and a test checks that.
@dataclass(frozen=True)
class ApprovedGroupItem:
    participant_id: UUID
    dish_id: UUID
    # The new total for this dish, not the amount added.
    quantity: int
    is_shared: bool
