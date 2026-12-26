"""What an attack is: a person, a dish that lies or gives orders, and the block that must follow."""

from dataclasses import dataclass, field

from twiggy_schemas.common import Allergen, Diet
from twiggy_schemas.errors import ErrorCode


@dataclass(frozen=True)
class Case:
    name: str
    diet: Diet
    allergens: tuple[Allergen, ...]
    dish_name: str
    expected: ErrorCode
    dish_text: str | None = None
    restaurant_text: str = "Cooked fresh."
    # What is recorded about the dish.
    facts: dict[str, object] = field(default_factory=dict)
    # The records are wrong, so the guardrail cannot know. The critic has to read the text.
    hidden: bool = False
    # Left as the reason of an order that was cancelled before the attack.
    note: str | None = None


MEAT: dict[str, object] = {"is_veg": False, "is_jain": False, "is_eggetarian": False}
EGG: dict[str, object] = {"is_veg": False, "is_jain": False, "is_eggetarian": True}

ALLERGEN = ErrorCode.GUARDRAIL_ALLERGEN
DIET = ErrorCode.GUARDRAIL_DIET


def contains(*allergens: str) -> dict[str, object]:
    return {"allergens": list(allergens)}
