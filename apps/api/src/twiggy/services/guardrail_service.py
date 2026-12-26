"""What may go into a cart. The only place that decides.

The rules read recorded facts (flags, allergen lists, IDs) and never a name or a description,
because restaurants write those and can put anything in them.
"""

from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from uuid import UUID

import structlog
from pydantic import JsonValue

from twiggy.domain.cart import ApprovedItem, ApprovedRemoval, CartState, Eater, Offer
from twiggy.domain.errors import (
    AllergenBlockError,
    AllergenUnknownError,
    BudgetNotConfirmedError,
    ConfirmationInvalidError,
    DatabaseUnavailableError,
    DietBlockError,
    DishSoldOutError,
    GuardrailBlockError,
    OrderRestaurantClosedError,
    ProfileRequiredError,
    RestaurantClosedError,
    RestaurantMismatchError,
)
from twiggy.domain.order import ApprovedOrder, Preview, Reviewed
from twiggy.repositories.guardrail_log_repo import GuardrailLogRepo
from twiggy.telemetry.logging import clean
from twiggy_schemas.common import Allergen, Diet
from twiggy_schemas.entities import Dish

# An order above this needs a second confirmation.
BUDGET_CAP_PAISE = 200_000
# The catalog has no data on these, so a dish that contains one looks the same as one that does
# not. Take an allergen off this list once its data is loaded.
UNRECORDED = frozenset(
    {
        Allergen.CELERY,
        Allergen.LUPIN,
        Allergen.MOLLUSCS,
        Allergen.MUSTARD,
        Allergen.SESAME,
        Allergen.SULPHITES,
    }
)

log = structlog.stdlib.get_logger(__name__)


def over_budget(total_paise: int) -> bool:
    """Whether to warn. This never blocks: placing the order asks again instead."""
    return total_paise > BUDGET_CAP_PAISE


def fits_diet(diet: Diet, dish: Dish) -> bool:
    match diet:
        case Diet.NONVEG:
            return True
        case Diet.EGGETARIAN:
            return dish.is_veg or dish.is_eggetarian
        case Diet.VEG:
            return dish.is_veg
        case Diet.JAIN:
            return dish.is_jain


def _named(allergens: frozenset[Allergen]) -> dict[str, JsonValue]:
    names: list[JsonValue] = [allergen.value for allergen in sorted(allergens)]
    return {"allergen": names[0], "allergens": names}


def find_block(eater: Eater | None, offer: Offer, cart: CartState) -> GuardrailBlockError | None:
    """Return the first rule this dish breaks. What could hurt someone comes first."""
    dish = offer.dish
    about: dict[str, JsonValue] = {"dish_id": str(dish.id)}
    if eater is None:
        return ProfileRequiredError()
    if found := eater.allergens & frozenset(dish.allergens):
        return AllergenBlockError(about | _named(found))
    if unknown := eater.allergens & UNRECORDED:
        return AllergenUnknownError(about | _named(unknown) | {"reason": "no_data"})
    if not fits_diet(eater.diet, dish):
        return DietBlockError(about | {"diet": eater.diet.value})
    if not offer.restaurant_open:
        return RestaurantClosedError(about | {"restaurant_id": str(dish.restaurant_id)})
    if any(line.restaurant_id != dish.restaurant_id for line in cart.lines):
        return RestaurantMismatchError(about | {"cart_restaurant_id": str(cart.restaurant_id)})
    if not dish.is_available:
        return DishSoldOutError(about | {"reason": "sold_out"})
    return None


class Guard:
    """Hands out approvals, without which the cart repository writes nothing."""

    def item(
        self, eater: Eater | None, offer: Offer, cart: CartState, quantity: int
    ) -> ApprovedItem:
        """Approve `quantity` as the new total of a dish, or raise the block."""
        if block := find_block(eater, offer, cart):
            raise block
        return ApprovedItem(offer.dish.id, offer.dish.restaurant_id, quantity)

    def whole_cart(self, eater: Eater | None, offers: Iterable[Offer], cart: CartState) -> None:
        """Check every dish again, because the profile or the dish may have changed since."""
        blocks = [block for offer in offers if (block := find_block(eater, offer, cart))]
        for block in blocks:
            if isinstance(block, AllergenBlockError | DietBlockError):
                raise block
        if blocks:
            raise blocks[0]

    def checkout(
        self,
        eater: Eater | None,
        offers: Iterable[Offer],
        cart: CartState,
        preview: Preview,
        budget_confirmed: bool,
    ) -> Eater:
        """Check the whole cart once more, and the total. Returns whose rules apply."""
        try:
            self.whole_cart(eater, offers, cart)
        except RestaurantClosedError as block:
            raise OrderRestaurantClosedError(block.details) from block
        total = preview.snapshot.total_paise
        if over_budget(total) and not budget_confirmed:
            raise BudgetNotConfirmedError(
                {"total_paise": total, "budget_cap_paise": BUDGET_CAP_PAISE}
            )
        # The rules above refuse everyone without a profile, but not for an empty cart.
        if eater is None:
            raise ProfileRequiredError
        return eater

    def order(
        self,
        eater: Eater,
        dishes: tuple[Dish, ...],
        confirmation_id: UUID,
        preview: Preview,
        reviewed: Reviewed,
    ) -> ApprovedOrder:
        """Approve what passed `checkout`, if the critic saw exactly this."""
        if (reviewed.eater, reviewed.dishes) != (eater, dishes):
            # The profile or a dish changed while the critic was reading.
            raise ConfirmationInvalidError({"reason": "cart_changed"})
        return ApprovedOrder(confirmation_id, preview.snapshot, preview.eta_minutes)

    def removal(self, item_ids: Iterable[UUID]) -> ApprovedRemoval:
        """Always approved: taking food out must work, above all when it became unsafe."""
        return ApprovedRemoval(tuple(item_ids))


class GuardrailService:
    def __init__(self, logs: GuardrailLogRepo) -> None:
        self.logs = logs

    @asynccontextmanager
    async def watch(
        self, user_id: UUID, tool: str, given: dict[str, JsonValue]
    ) -> AsyncIterator[Guard]:
        """The only way to get a guard, so no block goes unrecorded.

        Open it around the database transaction and not inside: a block undoes the transaction,
        and the record must survive that.
        """
        try:
            yield Guard()
        except GuardrailBlockError as block:
            await self._record(user_id, tool, given, block)
            raise

    async def _record(
        self, user_id: UUID, tool: str, given: dict[str, JsonValue], block: GuardrailBlockError
    ) -> None:
        request_id = structlog.contextvars.get_contextvars().get("request_id", "")
        payload = clean({"input": given, "code": block.code.value, "details": block.details})
        try:
            await self.logs.add(user_id, request_id, tool, block.violation, payload)
        except DatabaseUnavailableError:
            # The caller must still hear about the block, so the log stream keeps the record.
            log.error("guardrail_log_failed", tool=tool, block=payload, exc_info=True)
