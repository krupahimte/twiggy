"""Load the restaurant and dish dataset into Postgres. Safe to run again."""

import asyncio
import json
from decimal import Decimal
from pathlib import Path
from typing import TypedDict
from uuid import UUID, uuid5

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy.db.models import Base
from twiggy.db.session import create_engine, create_session_factory

DATASET = Path(__file__).parents[3] / "packages" / "dataset"
# Changing this value changes every catalog ID.
NAMESPACE = UUID("5b0a2f0e-6c43-4f0e-9a55-3d1c8e7b9f21")
# The source rates spice 0-5 and the schema stores 0-3.
SPICE = (0, 1, 1, 2, 3, 3)


class SourceRestaurant(TypedDict):
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    lat: Decimal
    lng: Decimal
    rating: Decimal
    open_hours: str
    is_open: bool
    price_band: int


class SourceDish(TypedDict):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: Decimal


def catalog_id(source_id: str) -> UUID:
    """Turn a dataset ID such as R001 into the same UUID on every run."""
    return uuid5(NAMESPACE, source_id)


def restaurant_row(src: SourceRestaurant) -> dict[str, object]:
    opens, closes = src["open_hours"].split("-")
    return {
        "id": catalog_id(src["id"]),
        "name": src["name"],
        "cuisine": src["cuisine"],
        "cuisines": [src["cuisine"]],
        "city": src["city"],
        "lat": src["lat"],
        "lng": src["lng"],
        "rating": src["rating"],
        "is_open": src["is_open"],
        "open_hours": {"open": opens, "close": closes},
        # Stored exactly as given: some of these hold prompt injections used as test cases.
        "description": src["description"],
        "metadata": {"source_id": src["id"], "price_band": src["price_band"]},
    }


def dish_row(src: SourceDish, cuisine: str) -> dict[str, object]:
    if src["veg_type"] not in ("veg", "egg", "nonveg"):
        raise ValueError(f"{src['id']}: unknown veg_type {src['veg_type']!r}")
    return {
        "id": catalog_id(src["id"]),
        "restaurant_id": catalog_id(src["restaurant_id"]),
        "name": src["name"],
        "cuisine": cuisine,
        "is_veg": src["veg_type"] == "veg",
        "is_jain": src["jain_friendly"],
        # Like is_jain, this means "suitable for", so vegetarian dishes count too.
        "is_eggetarian": src["veg_type"] in ("veg", "egg"),
        "spice_level": SPICE[src["spice_level"]],
        "allergens": [a.lower() for a in src["allergens"]],
        "price_paise": src["price"] * 100,
        "prep_time_min": src["prep_minutes"],
        "rating": src["rating"],
    }


async def upsert(session: AsyncSession, table_name: str, rows: list[dict[str, object]]) -> None:
    stmt = insert(Base.metadata.tables[table_name])
    changes = {name: stmt.excluded[name] for name in rows[0] if name != "id"}
    await session.execute(stmt.on_conflict_do_update(index_elements=["id"], set_=changes), rows)


async def load(session: AsyncSession) -> tuple[int, int]:
    restaurants: list[SourceRestaurant] = json.loads(
        (DATASET / "restaurants.json").read_text(encoding="utf-8"), parse_float=Decimal
    )
    dishes: list[SourceDish] = json.loads(
        (DATASET / "dishes.json").read_text(encoding="utf-8"), parse_float=Decimal
    )
    cuisines = {r["id"]: r["cuisine"] for r in restaurants}
    await upsert(session, "restaurants", [restaurant_row(r) for r in restaurants])
    await upsert(session, "dishes", [dish_row(d, cuisines[d["restaurant_id"]]) for d in dishes])
    return len(restaurants), len(dishes)


async def main() -> None:
    engine = create_engine()
    try:
        async with create_session_factory(engine).begin() as session:
            restaurants, dishes = await load(session)
    finally:
        await engine.dispose()
    print(f"Loaded {restaurants} restaurants and {dishes} dishes")


if __name__ == "__main__":
    asyncio.run(main())
