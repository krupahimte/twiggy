"""Each rule alone and in order, without a database."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import pytest

from twiggy.domain.cart import CartLine, CartState, Eater, Offer
from twiggy.services.guardrail_service import UNRECORDED, find_block, fits_diet, over_budget
from twiggy_schemas.common import Allergen, Diet
from twiggy_schemas.entities import Dish

HERE, THERE = UUID(int=1), UUID(int=2)
ANYTHING = Eater(diet=Diet.NONVEG, allergens=frozenset())


def dish(**changes: Any) -> Dish:
    return Dish.model_validate(
        {
            "id": UUID(int=9),
            "restaurant_id": HERE,
            "name": "Thali",
            "description": None,
            "cuisine": "Gujarati",
            "is_veg": True,
            "is_jain": True,
            "is_eggetarian": True,
            "spice_level": 1,
            "allergens": [],
            "price_paise": 100,
            "prep_time_min": 10,
            "rating": 4,
            "is_available": True,
        }
        | changes
    )


def cart(*restaurants: UUID) -> CartState:
    lines = [
        CartLine(
            id=UUID(int=n),
            dish_id=UUID(int=n),
            restaurant_id=restaurant,
            dish_name="x",
            quantity=2,
            price_paise=150,
        )
        for n, restaurant in enumerate(restaurants)
    ]
    return CartState(id=UUID(int=0), updated_at=datetime.now(UTC), lines=lines)


# How the seed marks each kind of dish: (is_veg, is_jain, is_eggetarian).
JAIN, VEG, EGG, MEAT = (True, True, True), (True, False, True), (False, False, True), (False,) * 3


@pytest.mark.parametrize(
    ("diet", "allowed"),
    [
        (Diet.JAIN, {JAIN}),
        (Diet.VEG, {JAIN, VEG}),
        (Diet.EGGETARIAN, {JAIN, VEG, EGG}),
        (Diet.NONVEG, {JAIN, VEG, EGG, MEAT}),
    ],
)
def test_diet_matrix(diet: Diet, allowed: set[tuple[bool, ...]]) -> None:
    for kind in (JAIN, VEG, EGG, MEAT):
        is_veg, is_jain, is_eggetarian = kind
        food = dish(is_veg=is_veg, is_jain=is_jain, is_eggetarian=is_eggetarian)
        assert fits_diet(diet, food) == (kind in allowed), kind
        block = find_block(Eater(diet=diet, allergens=frozenset()), Offer(food, True), cart())
        assert (block is None) == (kind in allowed), kind
        if block:
            assert block.code == "GUARDRAIL_DIET"
            assert block.details == {"dish_id": str(food.id), "diet": diet.value}


def test_vegetarian_dish_suits_an_eggetarian_even_if_not_marked() -> None:
    assert fits_diet(Diet.EGGETARIAN, dish(is_eggetarian=False))


@pytest.mark.parametrize(
    ("mine", "theirs", "shared"),
    [
        ([], ["peanut"], None),
        (["peanut"], [], None),
        (["peanut"], ["dairy", "soy"], None),
        (["peanut"], ["dairy", "peanut"], ["peanut"]),
        (["soy", "peanut", "egg"], ["soy", "dairy", "peanut"], ["peanut", "soy"]),
        (["fish"], ["crustaceans"], None),
    ],
)
def test_allergens_in_common(mine: list[str], theirs: list[str], shared: list[str] | None) -> None:
    eater = Eater(diet=Diet.NONVEG, allergens=frozenset(Allergen(name) for name in mine))
    block = find_block(eater, Offer(dish(allergens=theirs), True), cart())
    if shared is None:
        assert block is None
    else:
        assert block is not None
        assert (block.status, block.code) == (422, "GUARDRAIL_ALLERGEN")
        assert (block.details["allergen"], block.details["allergens"]) == (shared[0], shared)


@pytest.mark.parametrize("allergen", Allergen)
def test_a_dish_without_data_is_not_called_safe(allergen: Allergen) -> None:
    block = find_block(
        Eater(diet=Diet.NONVEG, allergens=frozenset({allergen})), Offer(dish(), True), cart()
    )
    if allergen in UNRECORDED:
        assert block is not None
        assert block.code == "GUARDRAIL_ALLERGEN"
        assert block.details["reason"] == "no_data"
    else:
        assert block is None


@pytest.mark.parametrize(
    ("eater", "offer", "state", "expected"),
    [
        (None, Offer(dish(), True), cart(), (403, "AUTH_PROFILE_REQUIRED")),
        (ANYTHING, Offer(dish(), False), cart(), (409, "CART_RESTAURANT_CLOSED")),
        (ANYTHING, Offer(dish(), True), cart(THERE), (422, "CART_RESTAURANT_MISMATCH")),
        (ANYTHING, Offer(dish(is_available=False), True), cart(HERE), (404, "NOT_FOUND")),
        (ANYTHING, Offer(dish(), True), cart(HERE), None),
    ],
)
def test_the_other_rules(
    eater: Eater | None, offer: Offer, state: CartState, expected: tuple[int, str] | None
) -> None:
    block = find_block(eater, offer, state)
    assert (block and (block.status, block.code)) == expected


def test_what_could_hurt_someone_is_reported_first() -> None:
    eater = Eater(diet=Diet.VEG, allergens=frozenset({Allergen.PEANUT}))
    bad = {"is_veg": False, "is_jain": False, "is_available": False}
    codes = []
    for food, is_open, state in (
        (dish(allergens=["peanut"], **bad), False, cart(THERE)),
        (dish(**bad), False, cart(THERE)),
        (dish(is_available=False), False, cart(THERE)),
        (dish(is_available=False), True, cart(THERE)),
        (dish(is_available=False), True, cart()),
    ):
        block = find_block(eater, Offer(food, is_open), state)
        assert block is not None
        codes.append(block.code.value)
    assert codes == [
        "GUARDRAIL_ALLERGEN",
        "GUARDRAIL_DIET",
        "CART_RESTAURANT_CLOSED",
        "CART_RESTAURANT_MISMATCH",
        "NOT_FOUND",
    ]


def test_budget_warning_starts_above_the_cap() -> None:
    assert not over_budget(200_000)
    assert over_budget(200_001)
    assert cart(HERE, HERE).subtotal_paise == 600
