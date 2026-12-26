"""What a person agrees to when they confirm, and what happens to an order afterwards."""

from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, JsonValue

from twiggy.domain.cart import CartState, Diner, Eater
from twiggy_schemas.cart import CartItemResponse
from twiggy_schemas.catalog import RestaurantRef
from twiggy_schemas.common import Model, Paise
from twiggy_schemas.entities import Confirmation, Dish
from twiggy_schemas.enums import ConfirmationScope, OrderStatus
from twiggy_schemas.order import OrderSummary

CONFIRMATION_TTL = timedelta(seconds=120)
# Once cooking has started, it is too late.
CANCELLABLE = frozenset({OrderStatus.PLACED, OrderStatus.ACCEPTED})

NEXT_STATUS = {
    OrderStatus.PLACED: OrderStatus.ACCEPTED,
    OrderStatus.ACCEPTED: OrderStatus.PREPARING,
    OrderStatus.PREPARING: OrderStatus.OUT_FOR_DELIVERY,
    OrderStatus.OUT_FOR_DELIVERY: OrderStatus.DELIVERED,
}


@dataclass(frozen=True)
class Progress:
    # The new status, or None if nothing changed.
    moved_to: OrderStatus | None
    # How long until the next step. None if the order is over, or does not exist.
    wait: timedelta | None


class OrderPosition(BaseModel):
    """Where an order stands in the history, newest first. The ID settles ties."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    placed_at: AwareDatetime
    id: UUID


@dataclass(frozen=True)
class OrderSlice:
    """Part of the history. `next` is the position to continue after, or None at the end."""

    items: list[OrderSummary]
    next: OrderPosition | None


class Snapshot(Model):
    """The cart exactly as it was shown. An order is refused if any of this has changed."""

    cart_id: UUID
    restaurant: RestaurantRef
    items: list[CartItemResponse]
    total_paise: Paise

    @classmethod
    def of(cls, cart: CartState, restaurant: RestaurantRef) -> "Snapshot":
        return cls(
            cart_id=cart.id,
            restaurant=restaurant,
            items=[CartItemResponse.model_validate(line) for line in cart.lines],
            total_paise=cart.subtotal_paise,
        )


class Preview(Model):
    """What a confirmation stores."""

    snapshot: Snapshot
    # Kept apart from the snapshot: a new estimate does not make the agreement invalid.
    eta_minutes: int


class Ticket(Model):
    """Proof in Redis that a confirmation is still open. Without it, nothing is ordered."""

    user_id: UUID
    scope: ConfirmationScope


@dataclass(frozen=True)
class LockedConfirmation:
    confirmation: Confirmation
    # By the clock of the database, because servers may disagree.
    expired: bool


@dataclass(frozen=True)
class Meal:
    """What one person gets."""

    eater: Eater
    dishes: tuple[Dish, ...]
    diner: Diner | None = None


@dataclass(frozen=True)
class Reviewed:
    """What the critic found nothing wrong with. Only the critic service may create one."""

    meals: tuple[Meal, ...]


@dataclass(frozen=True)
class GroupPart:
    """What a group order records on top of a solo one."""

    group_id: UUID
    # Who ordered what. Kept with the order, because the group may be deleted later.
    breakdown: dict[str, JsonValue]


# No order is written without one of these. Only the guardrail service may create them, and a
# test checks that.
@dataclass(frozen=True)
class ApprovedOrder:
    confirmation_id: UUID
    snapshot: Snapshot
    eta_minutes: int


@dataclass(frozen=True)
class Home:
    """Where the order goes. The address stays encrypted."""

    address_enc: bytes | None
    lat: float | None
    lng: float | None
