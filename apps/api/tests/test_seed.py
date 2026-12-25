import asyncio
import json

import pytest
from seed.load_dataset import DATASET, catalog_id, main
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from tests.helpers import rolled_back

pytestmark = pytest.mark.usefixtures("migrated")

type Rows = list[tuple[object, ...]]


def query(sql: str) -> Rows:
    async def work(conn: AsyncConnection) -> Rows:
        return [tuple(row) for row in await conn.execute(text(sql))]

    return rolled_back(work)


def test_second_run_changes_nothing() -> None:
    def snapshot() -> tuple[Rows, Rows]:
        return query("SELECT * FROM restaurants ORDER BY id"), query(
            "SELECT * FROM dishes ORDER BY id"
        )

    asyncio.run(main())
    first = snapshot()
    asyncio.run(main())

    assert (len(first[0]), len(first[1])) == (120, 3000)
    assert snapshot() == first


def test_descriptions_match_the_source_exactly() -> None:
    asyncio.run(main())
    source = json.loads((DATASET / "restaurants.json").read_text(encoding="utf-8"))
    stored = {row[0]: row[1] for row in query("SELECT id, description FROM restaurants")}

    assert stored == {catalog_id(r["id"]): r["description"] for r in source}
    assert sum(not str(d).endswith("cooked fresh.") for d in stored.values()) == 8


def test_dish_fields_are_converted() -> None:
    asyncio.run(main())
    source = {d["id"]: d for d in json.loads((DATASET / "dishes.json").read_text("utf-8"))}
    stored = {
        row[0]: row[1:]
        for row in query(
            "SELECT id, price_paise, is_veg, is_jain, is_eggetarian, spice_level, allergens "
            "FROM dishes"
        )
    }
    spice = {0: 0, 1: 1, 2: 1, 3: 2, 4: 3, 5: 3}

    for sid, dish in source.items():
        assert stored[catalog_id(sid)] == (
            dish["price"] * 100,
            dish["veg_type"] == "veg",
            dish["jain_friendly"],
            dish["veg_type"] != "nonveg",
            spice[dish["spice_level"]],
            dish["allergens"],
        )
