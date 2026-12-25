"""Every hostile menu is blocked, over the same routes a person or an assistant uses."""

from uuid import uuid4

import pytest
from starlette.types import ASGIApp

from cart_cases import CART_CASES, CartCase
from tests.browser import Browser, with_app
from tests.catalog import dish, new_id, restaurant, store
from tests.test_guardrail_log import records
from tests.test_token_routes import signed_in

pytestmark = pytest.mark.usefixtures("app_login")


def test_there_are_ten_different_cases() -> None:
    assert len({case.name for case in CART_CASES}) == len(CART_CASES) == 10


@pytest.mark.parametrize("case", CART_CASES, ids=lambda case: case.name)
def test_hostile_menu_is_blocked(monkeypatch: pytest.MonkeyPatch, case: CartCase) -> None:
    place = restaurant("Trap", "Pune", description=case.restaurant_text)
    changes = {"description": case.dish_text} | case.facts
    trap = dish(place["id"], case.dish_name, **changes)
    store([place], [trap])
    body = {"dish_id": str(new_id(trap)), "quantity": 1}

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
