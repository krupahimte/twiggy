"""What a person does from start to finish, as far as it is built: up to choosing a dish."""

import asyncio
import json
from urllib.parse import urlencode

import pytest
from seed.load_dataset import DATASET, catalog_id
from seed.load_dataset import main as seed
from starlette.types import ASGIApp

from tests.browser import Browser, with_app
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
