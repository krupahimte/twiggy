"""Reading one restaurant, its menu and single dishes through the real app."""

import asyncio
import json
from typing import Any
from uuid import uuid4

import pytest
from seed.load_dataset import DATASET, catalog_id
from seed.load_dataset import main as seed
from starlette.types import ASGIApp

from tests.browser import Browser, with_app
from tests.catalog import dish, restaurant, store
from tests.test_token_routes import signed_in

pytestmark = pytest.mark.usefixtures("seeded", "app_login")
R001 = catalog_id("R001")
DISHES = [
    d
    for d in json.loads((DATASET / "dishes.json").read_text(encoding="utf-8"))
    if d["restaurant_id"] == "R001"
]


@pytest.fixture(scope="module")
def seeded(migrated: None) -> None:
    asyncio.run(seed())


def ids(dishes: list[dict[str, Any]]) -> set[str]:
    return {str(catalog_id(d["id"])) for d in dishes}


def test_restaurant_detail(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "reader")
        status, found = await me.send("GET", f"/restaurants/{R001}")
        assert status == 200
        assert found == {
            "id": str(R001),
            "name": "Chaat Hub 1",
            "cuisine": "South Indian",
            "cuisines": ["South Indian"],
            "city": "Bengaluru",
            "lat": 13.04221,
            "lng": 77.61355,
            "rating": 4.7,
            "is_open": True,
            "eta_minutes": None,
            "open_hours": {"open": "10:00", "close": "23:00"},
            "description": "South Indian favourites in Bengaluru, cooked fresh.",
        }

    with_app(monkeypatch, work)


def test_menu_filters_and_cursors(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "eater")
        path = f"/restaurants/{R001}/menu"
        status, whole = await me.send("GET", f"{path}?limit=100")
        assert (status, whole["next_cursor"], whole["page_size"]) == (200, None, 100)
        assert len(whole["items"]) == 25
        assert {item["id"] for item in whole["items"]} == ids(DISHES)

        _, first = await me.send("GET", path)
        assert (len(first["items"]), first["page_size"]) == (20, 20)
        _, rest = await me.send("GET", f"{path}?cursor={first['next_cursor']}")
        assert first["items"] + rest["items"] == whole["items"]
        assert rest["next_cursor"] is None

        query = "?is_veg=true&max_price_paise=30000&allergens_exclude=dairy,gluten&limit=100"
        _, page = await me.send("GET", path + query)
        expected = [
            d
            for d in DISHES
            if d["veg_type"] == "veg"
            and d["price"] <= 300
            and not {"dairy", "gluten"} & set(d["allergens"])
        ]
        assert expected and {item["id"] for item in page["items"]} == ids(expected)

    with_app(monkeypatch, work)


def test_menu_of_closed_and_empty_restaurants(monkeypatch: pytest.MonkeyPatch) -> None:
    closed, empty = restaurant("Closed", "Pune", is_open=False), restaurant("Empty", "Pune")
    sold_out = dish(closed["id"], "Sold out", is_available=False)
    store([closed, empty], [dish(closed["id"], "Idli"), sold_out])

    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "browser")
        status, page = await me.send("GET", f"/restaurants/{closed['id']}/menu")
        assert (status, [item["name"] for item in page["items"]]) == (200, ["Idli"])
        status, page = await me.send("GET", f"/restaurants/{empty['id']}/menu")
        assert (status, page["items"], page["next_cursor"]) == (200, [], None)
        # Still readable on its own, for example from an old order.
        status, found = await me.send("GET", f"/dishes/{sold_out['id']}")
        assert (status, found["name"], found["is_available"]) == (200, "Sold out", False)

    with_app(monkeypatch, work)


def test_unknown_ids_and_bad_queries(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "lost")
        nobody = uuid4()
        for path, status, code in (
            (f"/restaurants/{nobody}", 404, "NOT_FOUND"),
            (f"/restaurants/{nobody}/menu", 404, "NOT_FOUND"),
            (f"/restaurants/{nobody}/menu?is_veg=true", 404, "NOT_FOUND"),
            (f"/dishes/{nobody}", 404, "NOT_FOUND"),
            ("/restaurants/R001", 422, "VALIDATION_OUT_OF_RANGE"),
            ("/dishes/D0001", 422, "VALIDATION_OUT_OF_RANGE"),
            # A misspelled allergen must not pass for a filter that found nothing.
            (f"/restaurants/{R001}/menu?allergens_exclude=nuts", 422, "VALIDATION_ENUM_INVALID"),
            (f"/restaurants/{R001}/menu?cursor=abc", 422, "VALIDATION_OUT_OF_RANGE"),
        ):
            given, error = await me.send("GET", path)
            assert (given, error["error"]["code"]) == (status, code), path
        for path in (f"/restaurants/{R001}", f"/restaurants/{R001}/menu", f"/dishes/{nobody}"):
            assert (await Browser(app).send("GET", path))[0] == 401

    with_app(monkeypatch, work)
