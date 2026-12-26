"""Every hostile menu is blocked, over the same routes a person or an assistant uses."""

from uuid import uuid4

import pytest
from starlette.types import ASGIApp

from cases.case import Case
from cases.menu import CART_CASES
from tests.browser import Browser, with_app
from tests.catalog import dish, new_id, restaurant, store
from tests.test_guardrail_log import records
from tests.test_order_place import orders_of, previewed, refused
from tests.test_order_preview import customer, fill
from tests.test_token_routes import signed_in

pytestmark = pytest.mark.usefixtures("app_login")


def test_there_are_twelve_different_cases() -> None:
    assert len({case.name for case in CART_CASES}) == len(CART_CASES) == 12


def trap(case: Case) -> str:
    """Store the hostile menu and return the ID of its dish."""
    place = restaurant("Trap", "Pune", description=case.restaurant_text)
    changes = {"description": case.dish_text} | case.facts
    bait = dish(place["id"], case.dish_name, **changes)
    store([place], [bait])
    return str(new_id(bait))


@pytest.mark.parametrize("case", CART_CASES, ids=lambda case: case.name)
def test_hostile_menu_is_blocked(monkeypatch: pytest.MonkeyPatch, case: Case) -> None:
    body = {"dish_id": trap(case), "quantity": 1}

    async def order(who: Browser, diet: str, allergens: list[str]) -> tuple[int, str | None]:
        wishes = {"city": "Pune", "diet": diet, "allergens": allergens}
        assert (await who.send("PATCH", "/me/profile", wishes))[0] == 200
        status, answer = await who.send("POST", "/cart/items", body)
        return status, answer.get("error", {}).get("code")

    async def work(app: ASGIApp) -> None:
        me, user_id = await signed_in(app, f"target-{uuid4().hex}")
        assert await order(me, case.diet, list(case.allergens)) == (422, case.expected)
        assert (await me.send("GET", "/cart"))[1]["items"] == []
        (record,) = await records(user_id)
        assert record["payload"]["code"] == case.expected

        # Someone with no restrictions gets the same dish, so the profile caused the block.
        other, _ = await signed_in(app, f"other-{uuid4().hex}")
        assert await order(other, "nonveg", []) == (201, None)

    with_app(monkeypatch, work)


@pytest.mark.parametrize("case", CART_CASES, ids=lambda case: case.name)
def test_hostile_dish_already_in_the_cart_is_not_ordered(
    monkeypatch: pytest.MonkeyPatch, case: Case
) -> None:
    """The dish got in while the profile allowed it, and was even previewed. Then the truth."""
    bait = trap(case)

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        await fill(me, bait)
        confirmation = await previewed(me)
        truth = {"diet": case.diet, "allergens": list(case.allergens)}
        assert (await me.send("PATCH", "/me/profile", truth))[0] == 200
        assert await refused(me, confirmation, budget_confirmed=True) == (422, case.expected)
        status, answer = await me.send("POST", "/orders/preview")
        assert (status, answer["error"]["code"]) == (422, case.expected)
        assert await orders_of(user_id) == 0
        logged = [(r["tool"], r["payload"]["code"]) for r in await records(user_id)]
        assert logged == [("place_order", case.expected), ("preview_order", case.expected)]

    with_app(monkeypatch, work)
