"""Preview, placement and tracking of orders."""

from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, Field, StringConstraints

from twiggy_schemas.cart import CartItemResponse
from twiggy_schemas.catalog import RestaurantRef
from twiggy_schemas.common import (
    CommaList,
    Flag,
    Model,
    Page,
    PageQuery,
    Paise,
    Quantity,
    Request,
    Timestamp,
    storable,
)
from twiggy_schemas.enums import OrderSource, OrderStatus

Reason = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=200), AfterValidator(storable)
]


class OrderPreviewRequest(Request):
    """Without a `cart_id`, the active cart is used."""

    cart_id: UUID | None = None


class OrderPreviewResponse(Model):
    """A confirmation waiting to be placed.

    Inferred: the shape of `items`, which reuses the cart's.
    """

    confirmation_id: UUID
    expires_at: Timestamp
    total_paise: Paise
    restaurant: RestaurantRef
    items: list[CartItemResponse]
    eta_minutes: int
    requires_budget_confirm: bool
    budget_cap_paise: Paise


class OrderPlaceRequest(Request):
    confirmation_id: UUID
    budget_confirmed: Flag = False


class OrderCancelRequest(Request):
    reason: Reason | None = None


class OrderQuery(PageQuery):
    status: CommaList[OrderStatus] | None = None


class OrderItemResponse(Model):
    """A line as it was when the order was placed.

    Inferred: every field.
    """

    id: UUID
    dish_id: UUID
    dish_name: str
    quantity: Quantity
    price_paise_at_order: Paise


class OrderEventResponse(Model):
    """One step in the timeline.

    Inferred: `note`.
    """

    status: OrderStatus
    at: Timestamp
    note: str | None


class OrderSummary(Model):
    """One row in the order history.

    Inferred: every field.
    """

    id: UUID
    status: OrderStatus
    restaurant: RestaurantRef
    total_paise: Paise
    eta_minutes: int
    source: OrderSource
    group_id: UUID | None
    placed_at: Timestamp


class OrderProgress(OrderSummary):
    """One order with its timeline, without the address. This is what assistants get to see.

    Inferred: every field except the existence of a timeline.
    """

    items: list[OrderItemResponse]
    timeline: list[OrderEventResponse]
    accepted_at: Timestamp | None
    delivered_at: Timestamp | None
    cancelled_at: Timestamp | None
    cancel_reason: str | None


class OrderDetail(OrderProgress):
    """One order in full, for its owner only."""

    delivery_address: str = Field(repr=False)


class OrderPage(Page[OrderSummary]):
    pass
