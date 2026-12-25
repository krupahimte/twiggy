"""The solo cart."""

from uuid import UUID

from twiggy_schemas.common import Model, Paise, Quantity, Request, Timestamp


class CartItemAddRequest(Request):
    dish_id: UUID
    quantity: Quantity


class CartItemUpdateRequest(Request):
    quantity: Quantity


class CartItemResponse(Model):
    """`price_paise` is the price of one."""

    id: UUID
    dish_id: UUID
    dish_name: str
    quantity: Quantity
    price_paise: Paise


class CartResponse(Model):
    """The active cart.

    Inferred: `restaurant_id` can be null, because an empty cart has no restaurant.
    """

    id: UUID
    restaurant_id: UUID | None
    items: list[CartItemResponse]
    subtotal_paise: Paise
    updated_at: Timestamp
