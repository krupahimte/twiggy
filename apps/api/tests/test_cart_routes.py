"""The cart through the real app: shapes, status codes and who may call."""

from typing import Any
from uuid import UUID, uuid4

import pytest
from starlette.types import ASGIApp

from tests.browser import Browser, with_app
from tests.catalog import dish, new_id, restaurant, store
from tests.test_guardrail_log import records
from tests.test_token_routes import new_token, signed_in

pytestmark = pytest.mark.usefixtures("app_login")


async def diner(app: ASGIApp, *allergens: str, diet: str = "veg") -> tuple[Browser, UUID]:
    me, user_id = await signed_in(app, f"diner-{uuid4().hex}")
    wishes = {"city": "Pune", "diet": diet, "allergens": list(allergens)}
    assert (await me.send("PATCH", "/me/profile", wishes))[0] == 200
    return me, user_id


def menu(is_open: bool = True, **dishes: dict[str, Any]) -> dict[str, str]:
    place = restaurant("Here", "Pune", is_open=is_open)
    rows = {name: dish(place["id"], name, **changes) for name, changes in dishes.items()}
    store([place], list(rows.values()))
    return {name: str(new_id(row)) for name, row in rows.items()} | {"place": str(place["id"])}


def test_the_documented_shape_from_empty_to_cleared(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={"price_paise": 5000})

    async def work(app: ASGIApp) -> None:
        me, _ = await diner(app)
        status, empty = await me.send("GET", "/cart")
        assert status == 200
        assert empty.keys() == {"id", "restaurant_id", "items", "subtotal_paise", "updated_at"}
        assert (empty["restaurant_id"], empty["items"], empty["subtotal_paise"]) == (None, [], 0)

        body = {"dish_id": ids["idli"], "quantity": 2}
        status, cart = await me.send("POST", "/cart/items", body)
        assert (status, cart["id"]) == (201, empty["id"])
        assert (cart["restaurant_id"], cart["subtotal_paise"]) == (ids["place"], 10000)
        (item,) = cart["items"]
        assert item == {
            "id": item["id"],
            "dish_id": ids["idli"],
            "dish_name": "idli",
            "quantity": 2,
            "price_paise": 5000,
        }
        assert await me.send("GET", "/cart") == (200, cart)

        path = f"/cart/items/{item['id']}"
        status, cart = await me.send("PATCH", path, {"quantity": 5})
        assert (status, cart["subtotal_paise"]) == (200, 25000)
        assert await me.send("DELETE", path) == (204, None)
        for method, change in (("DELETE", None), ("PATCH", {"quantity": 1})):
            status, error = await me.send(method, path, change)
            assert (status, error["error"]["code"]) == (404, "CART_ITEM_NOT_FOUND")
        assert (await me.send("POST", "/cart/items", body))[0] == 201
        assert await me.send("DELETE", "/cart") == (204, None)
        assert (await me.send("GET", "/cart"))[1]["items"] == []

    with_app(monkeypatch, work)


def test_every_block_has_its_code_and_a_record(monkeypatch: pytest.MonkeyPatch) -> None:
    here = menu(idli={}, satay={"allergens": ["peanut"]}, egg={"is_veg": False})
    there, closed = menu(momo={}), menu(is_open=False, dosa={})
    cases = [
        (here["satay"], 422, "GUARDRAIL_ALLERGEN", "allergen"),
        (here["egg"], 422, "GUARDRAIL_DIET", "diet"),
        (there["momo"], 422, "CART_RESTAURANT_MISMATCH", "other"),
        (closed["dosa"], 409, "CART_RESTAURANT_CLOSED", "closed_restaurant"),
    ]

    async def work(app: ASGIApp) -> None:
        me, user_id = await diner(app, "peanut")
        first = {"dish_id": here["idli"], "quantity": 1}
        before = (await me.send("POST", "/cart/items", first))[1]
        asked = []
        for number, (dish_id, status, code, _) in enumerate(cases):
            got, body = await me.send(
                "POST",
                "/cart/items",
                {"dish_id": dish_id, "quantity": 1},
                X_Request_ID=f"block-{number}",
            )
            error = body["error"]
            assert (got, error["code"]) == (status, code)
            assert error["details"]["dish_id"] == dish_id
            asked.append(error["request_id"])
        assert await me.send("GET", "/cart") == (200, before)
        found = [(r["request_id"], r["violation_type"]) for r in await records(user_id)]
        assert found == [
            (request_id, case[3]) for request_id, case in zip(asked, cases, strict=True)
        ]

    with_app(monkeypatch, work)


def test_no_profile_is_a_403(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "no-profile")
        body = {"dish_id": ids["idli"], "quantity": 1}
        status, error = await me.send("POST", "/cart/items", body)
        assert (status, error["error"]["code"]) == (403, "AUTH_PROFILE_REQUIRED")

    with_app(monkeypatch, work)


@pytest.mark.parametrize("quantity", [0, -1, 51, 1.5, "2", True, None])
def test_bad_quantities_are_refused(monkeypatch: pytest.MonkeyPatch, quantity: object) -> None:
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, _ = await diner(app)
        good = {"dish_id": ids["idli"], "quantity": 1}
        item = (await me.send("POST", "/cart/items", good))[1]["items"][0]
        for method, path, body in (
            ("POST", "/cart/items", good | {"quantity": quantity}),
            ("PATCH", f"/cart/items/{item['id']}", {"quantity": quantity}),
        ):
            status, error = await me.send(method, path, body)
            assert (status, error["error"]["code"]) == (422, "VALIDATION_OUT_OF_RANGE")
        # A price from the client is refused, not ignored.
        status, error = await me.send("POST", "/cart/items", good | {"price_paise": 1})
        assert (status, error["error"]["code"]) == (422, "VALIDATION_FIELD_UNKNOWN")
        assert (await me.send("GET", "/cart"))[1]["items"] == [item]

    with_app(monkeypatch, work)


def test_who_may_use_a_cart(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={}, satay={"allergens": ["peanut"]})

    async def work(app: ASGIApp) -> None:
        me, _ = await diner(app, "peanut")
        other, _ = await diner(app)
        body = {"dish_id": ids["idli"], "quantity": 1}
        cart = (await me.send("POST", "/cart/items", body))[1]
        path = f"/cart/items/{cart['items'][0]['id']}"

        for method, where, sent in (
            ("GET", "/cart", None),
            ("DELETE", "/cart", None),
            ("POST", "/cart/items", body),
            ("PATCH", path, {"quantity": 2}),
            ("DELETE", path, None),
        ):
            status, error = await Browser(app).send(method, where, sent)
            assert (status, error["error"]["code"]) == (401, "AUTH_TOKEN_MISSING")
            if method != "GET":
                status, error = await me.send(method, where, sent, X_CSRF_Token="wrong")
                assert (status, error["error"]["code"]) == (403, "AUTH_CSRF_MISMATCH")

        # Someone else's item looks like one that does not exist.
        for method, sent in (("PATCH", {"quantity": 2}), ("DELETE", None)):
            status, error = await other.send(method, path, sent)
            assert (status, error["error"]["code"]) == (404, "CART_ITEM_NOT_FOUND")

        # An assistant shops under the same rules.
        bearer = f"Bearer {(await new_token(me))['token']}"
        tool = Browser(app)
        status, more = await tool.send("POST", "/cart/items", body, Authorization=bearer)
        assert (status, more["items"][0]["quantity"]) == (201, 2)
        bad = body | {"dish_id": ids["satay"]}
        status, error = await tool.send("POST", "/cart/items", bad, Authorization=bearer)
        assert (status, error["error"]["code"]) == (422, "GUARDRAIL_ALLERGEN")
        assert await me.send("GET", "/cart") == (200, more)

    with_app(monkeypatch, work)
