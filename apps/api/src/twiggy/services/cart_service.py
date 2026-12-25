"""The user's cart. Every change runs under the guardrail."""

from dataclasses import dataclass
from uuid import UUID

from pydantic import JsonValue

from twiggy.domain.cart import MAX_QUANTITY, CartState
from twiggy.domain.errors import (
    CartItemNotFoundError,
    DishNotFoundError,
    QuantityTooHighError,
)
from twiggy.repositories.cart_repo import CartEdit, CartRepo
from twiggy.services.guardrail_service import Guard, GuardrailService, over_budget
from twiggy_schemas.cart import CartItemResponse, CartResponse


@dataclass(frozen=True)
class CartView:
    cart: CartResponse
    # Only a warning. The cart's response has no field for it, the order preview does.
    over_budget: bool


def _view(state: CartState) -> CartView:
    cart = CartResponse(
        id=state.id,
        restaurant_id=state.restaurant_id,
        items=[CartItemResponse.model_validate(line) for line in state.lines],
        subtotal_paise=state.subtotal_paise,
        updated_at=state.updated_at,
    )
    return CartView(cart, over_budget(state.subtotal_paise))


async def _put(edit: CartEdit, guard: Guard, dish_id: UUID, quantity: int) -> CartState:
    offer = await edit.offer(dish_id)
    if offer is None:
        raise DishNotFoundError
    approved = guard.item(await edit.eater(), offer, edit.before, quantity)
    if quantity > MAX_QUANTITY:
        raise QuantityTooHighError
    return await edit.put(approved)


class CartService:
    def __init__(self, carts: CartRepo, guardrail: GuardrailService) -> None:
        self.carts = carts
        self.guardrail = guardrail

    async def get(self, user_id: UUID) -> CartView:
        return _view(await self.carts.get(user_id))

    async def add(self, user_id: UUID, dish_id: UUID, quantity: int) -> CartView:
        """Add a dish, or more of one that is already in the cart."""
        given: dict[str, JsonValue] = {"dish_id": str(dish_id), "quantity": quantity}
        async with (
            self.guardrail.watch(user_id, "add_to_cart", given) as guard,
            self.carts.edit(user_id) as edit,
        ):
            have = sum(line.quantity for line in edit.before.lines if line.dish_id == dish_id)
            state = await _put(edit, guard, dish_id, have + quantity)
        return _view(state)

    async def change(self, user_id: UUID, item_id: UUID, quantity: int) -> CartView:
        """Set a quantity. Checked like a new dish, because the profile may have changed since."""
        given: dict[str, JsonValue] = {"item_id": str(item_id), "quantity": quantity}
        async with (
            self.guardrail.watch(user_id, "update_cart_item", given) as guard,
            self.carts.edit(user_id) as edit,
        ):
            found = [line.dish_id for line in edit.before.lines if line.id == item_id]
            if not found:
                raise CartItemNotFoundError
            state = await _put(edit, guard, found[0], quantity)
        return _view(state)

    async def remove(self, user_id: UUID, item_id: UUID) -> None:
        async with (
            self.guardrail.watch(user_id, "remove_from_cart", {"item_id": str(item_id)}) as guard,
            self.carts.edit(user_id) as edit,
        ):
            if item_id not in {line.id for line in edit.before.lines}:
                raise CartItemNotFoundError
            await edit.remove(guard.removal([item_id]))

    async def clear(self, user_id: UUID) -> None:
        async with (
            self.guardrail.watch(user_id, "clear_cart", {}) as guard,
            self.carts.edit(user_id) as edit,
        ):
            await edit.remove(guard.removal(line.id for line in edit.before.lines))
