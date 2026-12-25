"""A small catalog for tests, stored the way the seed does it."""

import asyncio
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import insert

from twiggy.db.models import Dish, Restaurant
from twiggy.db.session import create_owner_engine


def restaurant(name: str, city: str, **changes: object) -> dict[str, object]:
    cuisine = changes.get("cuisine", "South Indian")
    return {
        "id": uuid4(),
        "name": name,
        "cuisine": cuisine,
        "cuisines": [cuisine],
        "city": city,
        "lat": Decimal("12.9352"),
        "lng": Decimal("77.6245"),
        "rating": Decimal("4.0"),
        "is_open": True,
        "open_hours": {"open": "10:00", "close": "23:00"},
        "description": "Cooked fresh.",
    } | changes


def dish(restaurant_id: object, name: str, **changes: object) -> dict[str, object]:
    return {
        "id": uuid4(),
        "restaurant_id": restaurant_id,
        "name": name,
        "description": None,
        "cuisine": "South Indian",
        "is_veg": True,
        "is_jain": False,
        "is_eggetarian": True,
        "spice_level": 1,
        "allergens": [],
        "price_paise": 20000,
        "prep_time_min": 10,
        "rating": Decimal("4.0"),
        "is_available": True,
    } | changes


def store(restaurants: list[dict[str, object]], dishes: list[dict[str, object]]) -> None:
    """Save as the table owner, because the API itself may only read the catalog."""

    async def go() -> None:
        engine = create_owner_engine()
        async with engine.begin() as conn:
            if restaurants:
                await conn.execute(insert(Restaurant), restaurants)
            if dishes:
                await conn.execute(insert(Dish), dishes)
        await engine.dispose()

    asyncio.run(go())


def new_id(row: dict[str, object]) -> UUID:
    value = row["id"]
    assert isinstance(value, UUID)
    return value
