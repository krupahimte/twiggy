"""Reading and changing the cart. An access token may do this too, so assistants can shop."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from twiggy.services.cart_service import CartService
from twiggy.transport.auth import CurrentUser
from twiggy_schemas.cart import CartItemAddRequest, CartItemUpdateRequest, CartResponse

router = APIRouter(prefix="/cart")


def cart_service(request: Request) -> CartService:
    service: CartService = request.app.state.cart_service
    return service


Carts = Annotated[CartService, Depends(cart_service)]


@router.get("")
async def active(user: CurrentUser, carts: Carts) -> CartResponse:
    return (await carts.get(user.id)).cart


@router.delete("", status_code=204)
async def clear(user: CurrentUser, carts: Carts) -> None:
    await carts.clear(user.id)


@router.post("/items", status_code=201)
async def add(body: CartItemAddRequest, user: CurrentUser, carts: Carts) -> CartResponse:
    return (await carts.add(user.id, body.dish_id, body.quantity)).cart


@router.patch("/items/{item_id}")
async def change(
    item_id: UUID, body: CartItemUpdateRequest, user: CurrentUser, carts: Carts
) -> CartResponse:
    return (await carts.change(user.id, item_id, body.quantity)).cart


@router.delete("/items/{item_id}", status_code=204)
async def remove(item_id: UUID, user: CurrentUser, carts: Carts) -> None:
    await carts.remove(user.id, item_id)
