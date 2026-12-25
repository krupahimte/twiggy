"""A cart, the facts a change is judged by, and proof that a change was judged."""

from dataclasses import dataclass
from uuid import UUID

from pydantic import ConfigDict

from twiggy_schemas.common import Allergen, Diet, Model, Timestamp
from twiggy_schemas.entities import Dish

MAX_QUANTITY = 50


class Eater(Model):
    """Whose rules apply."""

    model_config = ConfigDict(frozen=True)

    diet: Diet
    allergens: frozenset[Allergen]


@dataclass(frozen=True)
class Offer:
    """A dish as it is right now, never from the menu cache."""

    dish: Dish
    restaurant_open: bool


class CartLine(Model):
    id: UUID
    dish_id: UUID
    restaurant_id: UUID
    dish_name: str
    quantity: int
    price_paise: int


class CartState(Model):
    id: UUID
    updated_at: Timestamp
    lines: list[CartLine]

    @property
    def restaurant_id(self) -> UUID | None:
        return self.lines[0].restaurant_id if self.lines else None

    @property
    def subtotal_paise(self) -> int:
        return sum(line.quantity * line.price_paise for line in self.lines)


# The repository writes nothing without one of these. Only the guardrail service may create them,
# and a test checks that.
@dataclass(frozen=True)
class ApprovedItem:
    dish_id: UUID
    restaurant_id: UUID
    # The new total for this dish, not the amount added.
    quantity: int


@dataclass(frozen=True)
class ApprovedRemoval:
    item_ids: tuple[UUID, ...]
