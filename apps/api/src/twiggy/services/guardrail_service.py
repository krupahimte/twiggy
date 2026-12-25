"""What may go into a cart. The only place that decides.

The rules read recorded facts (flags, allergen lists, IDs) and never a name or a description,
because restaurants write those and can put anything in them.
"""

from pydantic import JsonValue

from twiggy.domain.cart import CartState, Eater, Offer
from twiggy.domain.errors import (
    AllergenBlockError,
    AllergenUnknownError,
    DietBlockError,
    DishSoldOutError,
    GuardrailBlockError,
    ProfileRequiredError,
    RestaurantClosedError,
    RestaurantMismatchError,
)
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
