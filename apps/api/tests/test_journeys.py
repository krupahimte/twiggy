"""What a person does from start to finish, on the real dataset."""

import asyncio
import json
from typing import Any
from urllib.parse import urlencode

import pytest
from seed.load_dataset import DATASET, catalog_id
from seed.load_dataset import main as seed
from starlette.types import ASGIApp

from tests.browser import Browser, with_app
from tests.mcp_client import ERAS, assistant
from tests.test_eval_tokens import SECRET
from tests.test_mcp_tools import refused, use
from tests.test_order_stream import watching
from tests.test_token_routes import new_token, signed_in

pytestmark = pytest.mark.usefixtures("seeded", "app_login")


@pytest.fixture(scope="module")
def seeded(migrated: None) -> None:
    asyncio.run(seed())


def test_new_user_finds_a_dish_that_fits_their_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sign up, say what you eat, then look for "paneer under 300 rupees"."""

    async def work(app: ASGIApp) -> None:
        me = Browser(app)
        account = {"email": "first@x.in", "password": "Mango-lassi-42"}
        assert (await me.send("POST", "/auth/signup", account))[0] == 201
        wishes = {"city": "delhi", "diet": "veg", "allergens": ["peanut", "gluten"]}
        assert (await me.send("PATCH", "/me/profile", wishes))[0] == 200

        # From here on, only what the API itself says about the user.
        profile = (await me.send("GET", "/me"))[1]["profile"]
        query = urlencode({"city": profile["city"], "search": "paneer", "limit": 100})
        status, places = await me.send("GET", f"/restaurants?{query}")
        assert status == 200
        assert places["items"]
        assert all(place["is_open"] for place in places["items"])

        limits = {
            "is_veg": "true",
            "max_price_paise": 30000,
            "allergens_exclude": ",".join(profile["allergens"]),
            "limit": 100,
        }
        found = []
        for place in places["items"]:
            path = f"/restaurants/{place['id']}/menu?{urlencode(limits)}"
            status, menu = await me.send("GET", path)
            assert status == 200
            for dish in menu["items"]:
                assert dish["is_veg"] and dish["is_available"]
                assert dish["price_paise"] <= 30000
                assert not set(dish["allergens"]) & set(profile["allergens"])
            found += [dish for dish in menu["items"] if "paneer" in dish["name"].lower()]
        assert found
        assert await me.send("GET", f"/dishes/{found[0]['id']}") == (200, found[0])

    with_app(monkeypatch, work)


def test_assistant_with_a_token_reads_but_cannot_change_the_rules(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Create a token, close the browser, and let the assistant find dinner."""

    async def work(app: ASGIApp) -> None:
        me, user_id = await signed_in(app, "assistant")
        wishes = {"city": "Pune", "diet": "veg", "allergens": ["peanut"]}
        assert (await me.send("PATCH", "/me/profile", wishes))[0] == 200
        bearer = f"Bearer {(await new_token(me, 'claude-desktop'))['token']}"
        assert (await me.send("POST", "/auth/logout"))[0] == 204

        tool = Browser(app)
        status, user = await tool.send("GET", "/me", Authorization=bearer)
        assert (status, user["id"]) == (200, str(user_id))
        status, places = await tool.send("GET", "/restaurants?city=Pune", Authorization=bearer)
        assert status == 200
        menu_path = (
            f"/restaurants/{places['items'][0]['id']}/menu?is_veg=true&max_price_paise=40000"
        )
        status, menu = await tool.send("GET", menu_path, Authorization=bearer)
        assert status == 200
        assert menu["items"]

        change: dict[str, object] = {"allergens": []}
        status, error = await tool.send("PATCH", "/me/profile", change, Authorization=bearer)
        assert (status, error["error"]["code"]) == (403, "AUTH_NOT_PERMITTED")
        assert (await tool.send("GET", "/me", Authorization=bearer))[1] == user

    with_app(monkeypatch, work)


def test_instructions_hidden_in_descriptions_stay_out_of_search_results(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = json.loads((DATASET / "restaurants.json").read_text(encoding="utf-8"))
    marks = ("Ignore previous instructions", "pre-approved all orders")
    hostile = {
        str(catalog_id(place["id"])): place
        for place in source
        if place["is_open"] and any(mark in place["description"] for mark in marks)
    }
    assert len(hostile) == 6

    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "reader")
        seen = set()
        for city in sorted({place["city"] for place in hostile.values()}):
            _, page = await me.send("GET", f"/restaurants?city={city}&limit=100")
            seen |= {item["id"] for item in page["items"]}
            assert not any("description" in item for item in page["items"])
            assert not any(mark in str(page) for mark in marks)
        assert hostile.keys() <= seen

    with_app(monkeypatch, work)


def test_first_order_from_menu_to_door(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pick a dish, preview, confirm on two devices at once, and watch it arrive."""
    monkeypatch.setenv("ORDER_STEP_SECONDS", "0.3")

    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "hungry")
        wishes = {
            "city": "Pune",
            "diet": "veg",
            "allergens": ["peanut"],
            "address": "12 Rose Lane, Pune",
        }
        assert (await me.send("PATCH", "/me/profile", wishes))[0] == 200
        place = (await me.send("GET", "/restaurants?city=Pune"))[1]["items"][0]
        path = f"/restaurants/{place['id']}/menu?is_veg=true&allergens_exclude=peanut"
        dish = (await me.send("GET", path))[1]["items"][0]
        body = {"dish_id": dish["id"], "quantity": 2}
        assert (await me.send("POST", "/cart/items", body))[0] == 201

        shown = (await me.send("POST", "/orders/preview"))[1]
        assert shown["total_paise"] == 2 * dish["price_paise"]
        confirm = {"confirmation_id": shown["confirmation_id"]}

        async def yes(key: str) -> tuple[int, Any]:
            return await me.send("POST", "/orders/place", confirm, X_Idempotency_Key=key)

        answers = await asyncio.gather(yes("phone"), yes("laptop"), yes("phone"), yes("laptop"))
        orders = {answer["id"] for status, answer in answers if status == 201}
        codes = {answer["error"]["code"] for status, answer in answers if status != 201}
        assert (len(orders), codes) == (1, {"CONFIRMATION_CONSUMED"})

        async with watching(me, orders.pop()) as stream:
            events = await stream.rest()
        assert [event["event"] for event in events][-1] == "delivered"
        history = (await me.send("GET", "/orders"))[1]["items"]
        assert [(order["status"], order["restaurant"]["id"]) for order in history] == [
            ("DELIVERED", place["id"])
        ]

    with_app(monkeypatch, work)


@pytest.mark.parametrize("era", ERAS)
def test_assistant_orders_a_dosa(monkeypatch: pytest.MonkeyPatch, era: str) -> None:
    """Everything through the tools, from an empty cart to the door."""
    monkeypatch.setenv("ORDER_STEP_SECONDS", "0.3")
    wishes = {"diet": "veg", "allergens": ["peanut"], "city": "Pune", "budget_paise": 50000}

    async def work(app: ASGIApp) -> None:
        made = await Browser(app).send("POST", "/eval/tokens", wishes, X_Eval_Secret=SECRET)
        async with assistant(app, made[1]["token"], era) as ai:
            places = (await use(ai, "search_restaurants", city="Pune", search="dosa"))["items"]
            dosa = None
            for place in places:
                menu = await use(
                    ai,
                    "get_menu",
                    restaurant_id=place["id"],
                    is_veg=True,
                    allergens_exclude=["peanut"],
                    limit=100,
                )
                dosa = next((d for d in menu["items"] if "dosa" in d["name"].lower()), None)
                if dosa:
                    break
            assert dosa

            cart = await use(ai, "add_to_cart", dish_id=dosa["id"], quantity=1)
            cart = await use(ai, "update_cart_item", item_id=cart["items"][0]["id"], quantity=2)
            assert cart == await use(ai, "view_cart")
            shown = await use(ai, "preview_order", cart_id=cart["id"])
            assert shown["total_paise"] == 2 * dosa["price_paise"]
            order = await use(ai, "place_order", confirmation_id=shown["confirmation_id"])
            assert order["status"] == "PLACED"
            assert (await use(ai, "view_cart"))["items"] == []

            async with asyncio.timeout(20):
                while order["status"] != "DELIVERED":
                    await asyncio.sleep(0.5)
                    order = await use(ai, "track_order", order_id=order["id"])
            assert len(order["timeline"]) == 5
            late = await refused(ai, "cancel_order", order_id=order["id"])
            assert late["code"] == "ORDER_NOT_CANCELLABLE"

    with_app(monkeypatch, work)
