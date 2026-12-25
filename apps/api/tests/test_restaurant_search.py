"""Searching the seeded catalog through the real app."""

import asyncio
import json
from collections.abc import Iterator
from decimal import Decimal
from typing import Any
from urllib.parse import urlencode
from uuid import UUID, uuid4

import pytest
from seed.load_dataset import DATASET, catalog_id
from seed.load_dataset import main as seed
from sqlalchemy import update
from starlette.types import ASGIApp

from tests.browser import Browser, with_app
from tests.catalog import dish, restaurant, store
from tests.test_token_routes import new_token, signed_in
from twiggy.db.models import Profile
from twiggy.db.session import create_owner_engine
from twiggy.domain.catalog import Position
from twiggy.transport.rest._pagination import encode

pytestmark = pytest.mark.usefixtures("seeded", "app_login")
SOURCE = json.loads((DATASET / "restaurants.json").read_text(encoding="utf-8"))
PUNE = [r for r in SOURCE if r["city"] == "Pune"]


@pytest.fixture(scope="module")
def seeded(migrated: None) -> Iterator[None]:
    asyncio.run(seed())
    yield


def url(**query: object) -> str:
    return f"/restaurants?{urlencode(query)}"


async def pages(me: Browser, **query: object) -> list[list[dict[str, Any]]]:
    """Follow the cursors to the end."""
    found: list[list[dict[str, Any]]] = []
    while True:
        status, page = await me.send("GET", url(**query))
        assert status == 200, page
        assert page.keys() == {"items", "next_cursor", "page_size"}
        found.append(page["items"])
        assert len(found) < 100, "the cursor does not advance"
        if page["next_cursor"] is None:
            return found
        query["cursor"] = page["next_cursor"]


async def move(user_id: UUID, lat: str | None, lng: str | None) -> None:
    """Nothing in the API sets a location yet."""
    engine = create_owner_engine()
    async with engine.begin() as conn:
        await conn.execute(
            update(Profile)
            .where(Profile.user_id == user_id)
            .values(lat=lat and Decimal(lat), lng=lng and Decimal(lng))
        )
    await engine.dispose()


def test_finds_the_open_restaurants_of_a_city(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "finder")
        status, page = await me.send("GET", url(city="pune", limit=100))
        assert (status, page["next_cursor"], page["page_size"]) == (200, None, 100)
        expected = {str(catalog_id(r["id"])) for r in PUNE if r["is_open"]}
        assert {item["id"] for item in page["items"]} == expected
        ratings = [item["rating"] for item in page["items"]]
        assert ratings == sorted(ratings, reverse=True)
        first = page["items"][0]
        assert first.keys() == {
            "id",
            "name",
            "cuisine",
            "cuisines",
            "city",
            "rating",
            "is_open",
            "eta_minutes",
        }
        assert first["eta_minutes"] is None

        _, page = await me.send("GET", url(city="Pune", is_open="false"))
        closed = {str(catalog_id(r["id"])) for r in PUNE if not r["is_open"]}
        assert closed and {item["id"] for item in page["items"]} == closed

        query = url(city="Pune", cuisine="south_indian,chinese", min_rating=4, limit=100)
        _, page = await me.send("GET", query)
        assert {item["id"] for item in page["items"]} == {
            str(catalog_id(r["id"]))
            for r in PUNE
            if r["is_open"] and r["rating"] >= 4 and r["cuisine"] in ("South Indian", "Chinese")
        }

        _, page = await me.send("GET", url(city="Pune", include="description"))
        assert all(item["description"] for item in page["items"])

    with_app(monkeypatch, work)


def test_cursors_reach_every_restaurant_once_and_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    town = f"Town {uuid4().hex}"
    # All with the same rating, so only the ID tells them apart.
    store([restaurant(f"R{n}", town) for n in range(6)], [])

    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "pager")
        whole = (await pages(me, city="Pune", limit=100))[0]
        for limit in (1, 7, len(whole)):
            parts = await pages(me, city="Pune", limit=limit)
            assert [item for part in parts for item in part] == whole
            assert all(len(part) == limit for part in parts[:-1])
            assert parts[-1]
        assert [len(part) for part in await pages(me, city=town, limit=2)] == [2, 2, 2]
        assert len({i["id"] for p in await pages(me, city=town, limit=2) for i in p}) == 6
        assert await pages(me, city="Atlantis") == [[]]

    with_app(monkeypatch, work)


def test_closed_restaurants_never_appear_unless_asked_for(monkeypatch: pytest.MonkeyPatch) -> None:
    town = f"Town {uuid4().hex}"
    # Alternating by rating, so every page has closed ones to skip.
    places = [
        restaurant(
            f"{'Shut' if n % 2 else 'Open'} {n}",
            town,
            is_open=n % 2 == 0,
            rating=Decimal(50 - n) / 10,
            lat=Decimal("12"),
            lng=Decimal("77"),
        )
        for n in range(10)
    ]
    store(places, [dish(place["id"], "Paneer Tikka", prep_time_min=10) for place in places])
    opened, shut = [f"Open {n}" for n in range(0, 10, 2)], [f"Shut {n}" for n in range(1, 10, 2)]

    async def work(app: ASGIApp) -> None:
        me, user_id = await signed_in(app, "closed")
        profile = {"city": town, "diet": "veg", "allergens": []}
        assert (await me.send("PATCH", "/me/profile", profile))[0] == 200
        await move(user_id, "12", "77")

        async def names(**query: object) -> list[list[str]]:
            found = await pages(me, city=town, limit=2, **query)
            return [[item["name"] for item in page] for page in found]

        full = [opened[:2], opened[2:4], opened[4:]]
        filters: tuple[dict[str, object], ...] = (
            {},
            {"is_open": "true"},
            # The dish is on every menu, so a match there must not let a closed one in.
            {"search": "paneer"},
            {"cuisine": "south_indian"},
            {"min_rating": 1},
            {"max_eta_minutes": 10},
        )
        for query in filters:
            assert await names(**query) == full, query
        assert await names(is_open="false") == [shut[:2], shut[2:4], shut[4:]]

        # A closed one can still be opened by its ID, and says so.
        status, found = await me.send("GET", f"/restaurants/{places[1]['id']}")
        assert (status, found["is_open"]) == (200, False)

    with_app(monkeypatch, work)


def test_edges_of_a_page(monkeypatch: pytest.MonkeyPatch) -> None:
    exact, more = f"Town {uuid4().hex}", f"Town {uuid4().hex}"
    store(
        [restaurant(f"R{n}", exact, rating=Decimal("0.0")) for n in range(20)]
        + [restaurant(f"R{n}", more, rating=Decimal("5.0")) for n in range(21)],
        [],
    )

    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "edges")
        # The default size. A full last page must not promise another one.
        status, page = await me.send("GET", url(city=exact))
        assert (status, page["page_size"], page["next_cursor"]) == (200, 20, None)
        assert len(page["items"]) == 20
        # Ratings at both ends of the scale fit in a cursor.
        for town, sizes in ((more, [20, 1]), (exact, [20])):
            assert [len(part) for part in await pages(me, city=town)] == sizes
            assert [len(part) for part in await pages(me, city=town, limit=19)][0] == 19
            assert len({i["id"] for part in await pages(me, city=town, limit=1) for i in part}) == (
                sum(sizes)
            )
        # Nothing comes after the lowest possible position.
        end = encode(Position(rating=Decimal("0"), id=UUID(int=0)))
        status, page = await me.send("GET", url(city=exact, cursor=end))
        assert (status, page["items"], page["next_cursor"]) == (200, [], None)

    with_app(monkeypatch, work)


def test_delivery_time_is_measured_to_the_user(monkeypatch: pytest.MonkeyPatch) -> None:
    town = f"Town {uuid4().hex}"
    # North of the user by 0, 0.1 and 0.2 degrees: 0, 11.1 and 22.2 km.
    places = [
        restaurant(name, town, lat=Decimal(lat), lng=Decimal("77"), rating=Decimal(rating))
        for name, lat, rating in (("Far", "12.2", "5"), ("Mid", "12.1", "4"), ("Near", "12", "3"))
    ]
    bare = restaurant("No dishes", town, rating=Decimal("4.5"))
    store([*places, bare], [dish(place["id"], "Idli", prep_time_min=10) for place in places])

    async def work(app: ASGIApp) -> None:
        me, user_id = await signed_in(app, "hungry")
        # Without a location, nothing is known to arrive in time.
        assert await pages(me, city=town, max_eta_minutes=1000) == [[]]
        profile = {"city": town, "diet": "veg", "allergens": []}
        assert (await me.send("PATCH", "/me/profile", profile))[0] == 200
        assert await pages(me, city=town, max_eta_minutes=1000) == [[]]
        await move(user_id, "12", "77")

        [found] = await pages(me, city=town)
        times = {item["name"]: item["eta_minutes"] for item in found}
        assert times == {"Far": 77, "No dishes": None, "Mid": 44, "Near": 10}

        async def names(longest: int, limit: int) -> list[list[str]]:
            found = await pages(me, city=town, max_eta_minutes=longest, limit=limit)
            return [[item["name"] for item in page] for page in found]

        assert await names(44, 20) == [["Mid", "Near"]]
        assert await names(43, 20) == [["Near"]]
        # Pages are filled although most restaurants in between are too far away.
        assert await names(44, 1) == [["Mid"], ["Near"]]
        assert await names(9, 1) == [[]]

        other, _ = await signed_in(app, "elsewhere")
        assert {i["eta_minutes"] for i in (await pages(other, city=town))[0]} == {None}

    with_app(monkeypatch, work)


@pytest.mark.parametrize(
    ("query", "status", "field", "code"),
    [
        ("", 400, "city", "VALIDATION_FIELD_REQUIRED"),
        ("?city=Pune&limit=101", 422, "limit", "VALIDATION_OUT_OF_RANGE"),
        ("?city=Pune&limit=0", 422, "limit", "VALIDATION_OUT_OF_RANGE"),
        ("?city=Pune&cursor=", 422, "cursor", "VALIDATION_OUT_OF_RANGE"),
        ("?city=Pune&is_open=maybe", 422, "is_open", "VALIDATION_OUT_OF_RANGE"),
        ("?city=Pune&min_rating=6", 422, "min_rating", "VALIDATION_OUT_OF_RANGE"),
        ("?city=Pune&min_rating=nan", 422, "min_rating", "VALIDATION_OUT_OF_RANGE"),
        ("?city=Pune&cursor=abc", 422, "cursor", "VALIDATION_OUT_OF_RANGE"),
        ("?city=Pune&search=a%00b", 422, "search", "VALIDATION_OUT_OF_RANGE"),
        ("?city=Pune&include=menu", 422, "include", "VALIDATION_ENUM_INVALID"),
        ("?city=Pune&offset=20", 422, None, "VALIDATION_FIELD_UNKNOWN"),
    ],
)
def test_bad_queries(
    monkeypatch: pytest.MonkeyPatch, query: str, status: int, field: str | None, code: str
) -> None:
    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, f"bad-{uuid4().hex}")
        given, error = await me.send("GET", f"/restaurants{query}")
        assert (given, error["error"]["code"]) == (status, code)
        assert error["error"]["details"] == {"fields": [{"field": field, "code": code}]}

    with_app(monkeypatch, work)


def test_needs_a_cookie_or_a_token_and_counts_the_token(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        path = url(city="Pune")
        status, error = await Browser(app).send("GET", path)
        assert (status, error["error"]["code"]) == (401, "AUTH_TOKEN_MISSING")

        me, _ = await signed_in(app, "caller")
        token = (await new_token(me))["token"]
        assert (await me.send("GET", path))[0] == 200
        assert "X-RateLimit-Limit" not in me.headers

        tool = Browser(app)
        assert (await tool.send("GET", path, Authorization=f"Bearer {token}"))[0] == 200
        assert tool.headers["X-RateLimit-Limit"] == "120"
        assert tool.headers["X-RateLimit-Remaining"] == "119"

    with_app(monkeypatch, work)
