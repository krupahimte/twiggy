"""What a person agrees to when they confirm, and what happens to an order afterwards."""

from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from twiggy.domain.cart import CartState
from twiggy_schemas.cart import CartItemResponse
from twiggy_schemas.catalog import RestaurantRef
from twiggy_schemas.common import Model, Paise
from twiggy_schemas.entities import Confirmation
from twiggy_schemas.enums import ConfirmationScope

CONFIRMATION_TTL = timedelta(seconds=120)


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
