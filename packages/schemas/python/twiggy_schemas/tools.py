"""What the assistant tools take.

A tool has one flat list of arguments. Where REST puts an ID in the address, the tool adds it to
the model of the body or query, so both always follow the same rules.
"""

from uuid import UUID

from twiggy_schemas.cart import CartItemUpdateRequest
from twiggy_schemas.catalog import MenuQuery
from twiggy_schemas.common import Request
from twiggy_schemas.order import OrderCancelRequest


class NoArguments(Request):
    pass


class MenuArguments(MenuQuery):
    restaurant_id: UUID


class CartItemUpdateArguments(CartItemUpdateRequest):
    item_id: UUID


class CartItemArguments(Request):
    item_id: UUID


class OrderArguments(Request):
    order_id: UUID


class OrderCancelArguments(OrderCancelRequest):
    order_id: UUID
