"""Load the restaurant and dish dataset into Postgres. Safe to run again."""

import asyncio
import json
import re
from decimal import Decimal
from pathlib import Path
from typing import TypedDict
from uuid import UUID, uuid5

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy.db.models import Base
from twiggy.db.session import create_owner_engine, create_session_factory
from twiggy_schemas.common import Allergen

DATASET = Path(__file__).parents[3] / "packages" / "dataset"
# Changing this value changes every catalog ID.
NAMESPACE = UUID("5b0a2f0e-6c43-4f0e-9a55-3d1c8e7b9f21")
ALLERGENS = {
    "dairy": Allergen.DAIRY,
    "egg": Allergen.EGG,
    "gluten": Allergen.GLUTEN,
    "peanut": Allergen.PEANUT,
    # Every dish with this value is crab or prawn. A mollusc dish would need its own value.
    "shellfish": Allergen.CRUSTACEANS,
    "soy": Allergen.SOY,
    "tree_nut": Allergen.TREE_NUT,
}
# The dataset never declares these, so the dish name is the only evidence.
NAME_TAGS = (
    (re.compile(r"fish", re.IGNORECASE), Allergen.FISH),
    # A whole word for "til", which is also inside "lentil".
    (re.compile(r"sesame|\btil\b", re.IGNORECASE), Allergen.SESAME),
)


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


def unmapped_allergens(dishes: list[SourceDish]) -> list[str]:
    return [
        f"{d['id']} {d['name']}: {a!r}"
        for d in dishes
        for a in d["allergens"]
        if a.lower() not in ALLERGENS
    ]


def name_tags(src: SourceDish) -> list[Allergen]:
    """Allergens the name reveals but the dataset does not list."""
    declared = {ALLERGENS[a.lower()] for a in src["allergens"]}
    return [tag for rule, tag in NAME_TAGS if rule.search(src["name"]) and tag not in declared]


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
        "spice_level": src["spice_level"],
        "allergens": [*(ALLERGENS[a.lower()] for a in src["allergens"]), *name_tags(src)],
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
    # Dropping an unknown value would make a dish look safe, so nothing is loaded at all.
    if unmapped := unmapped_allergens(dishes):
        for line in unmapped:
            print(f"rejected allergen: {line}")
        raise ValueError(f"{len(unmapped)} allergen values are not in the vocabulary")
    for dish in dishes:
        for tag in name_tags(dish):
            print(f"auto-tag: {dish['id']} {dish['name']}: {tag}")
    cuisines = {r["id"]: r["cuisine"] for r in restaurants}
    await upsert(session, "restaurants", [restaurant_row(r) for r in restaurants])
    await upsert(session, "dishes", [dish_row(d, cuisines[d["restaurant_id"]]) for d in dishes])
    return len(restaurants), len(dishes)


async def main() -> None:
    engine = create_owner_engine()
    try:
        async with create_session_factory(engine).begin() as session:
            restaurants, dishes = await load(session)
    finally:
        await engine.dispose()
    print(f"Loaded {restaurants} restaurants and {dishes} dishes")


if __name__ == "__main__":
    asyncio.run(main())
