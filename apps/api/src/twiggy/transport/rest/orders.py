"""Previewing, placing and following orders. An access token may do this too."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request

from twiggy.domain.order import OrderPosition
from twiggy.services.confirmation_service import ConfirmationService
from twiggy.services.order_service import OrderService
from twiggy.services.rate_limit_service import PLACE_PER_USER, PREVIEW_PER_USER
from twiggy.transport.auth import CurrentUser
from twiggy.transport.rate_limit import count
from twiggy.transport.rest._pagination import decode_as, encode
from twiggy_schemas.order import (
    OrderCancelRequest,
    OrderDetail,
    OrderPage,
    OrderPlaceRequest,
    OrderPreviewRequest,
    OrderPreviewResponse,
    OrderQuery,
)

router = APIRouter(prefix="/orders")


def confirmation_service(request: Request) -> ConfirmationService:
    service: ConfirmationService = request.app.state.confirmation_service
    return service


def order_service(request: Request) -> OrderService:
    service: OrderService = request.app.state.order_service
    return service


Confirmations = Annotated[ConfirmationService, Depends(confirmation_service)]
Orders = Annotated[OrderService, Depends(order_service)]
IdempotencyKey = Annotated[str, Header(alias="X-Idempotency-Key", min_length=1, max_length=255)]


@router.post("/preview", status_code=201)
async def preview(
    request: Request,
    user: CurrentUser,
    confirmations: Confirmations,
    body: OrderPreviewRequest | None = None,
) -> OrderPreviewResponse:
    await count(request, request.app.state.rate_limits, PREVIEW_PER_USER, str(user.id))
    return await confirmations.preview(user.id, body.cart_id if body else None)


@router.post("/place", status_code=201)
async def place(
    request: Request,
    body: OrderPlaceRequest,
    user: CurrentUser,
    orders: Orders,
    key: IdempotencyKey,
) -> OrderDetail:
    await count(request, request.app.state.rate_limits, PLACE_PER_USER, str(user.id))
    return await orders.place(user.id, body.confirmation_id, body.budget_confirmed, key)


@router.get("")
async def history(
    query: Annotated[OrderQuery, Query()], user: CurrentUser, orders: Orders
) -> OrderPage:
    found = await orders.history(user.id, query, decode_as(OrderPosition, query.cursor))
    return OrderPage(items=found.items, next_cursor=encode(found.next), page_size=query.limit)


@router.get("/{order_id}")
async def order(order_id: UUID, user: CurrentUser, orders: Orders) -> OrderDetail:
    return await orders.get(user.id, order_id)


@router.post("/{order_id}/cancel")
async def cancel(
    order_id: UUID, user: CurrentUser, orders: Orders, body: OrderCancelRequest | None = None
) -> OrderDetail:
    return await orders.cancel(user.id, order_id, body.reason if body else None)
