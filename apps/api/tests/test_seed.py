import asyncio
import json
from decimal import Decimal

import pytest
from seed.load_dataset import (
    DATASET,
    SourceDish,
    catalog_id,
    dish_row,
    main,
    name_tags,
    unmapped_allergens,
)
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

    for sid, dish in source.items():
        assert stored[catalog_id(sid)] == (
            dish["price"] * 100,
            dish["veg_type"] == "veg",
            dish["jain_friendly"],
            dish["veg_type"] != "nonveg",
            dish["spice_level"],
            ["crustaceans" if a == "shellfish" else a for a in dish["allergens"]]
            + (["fish"] if "fish" in dish["name"].lower() else []),
        )


def test_every_auto_tag_is_printed(capsys: pytest.CaptureFixture[str]) -> None:
    asyncio.run(main())
    tags = [line for line in capsys.readouterr().out.splitlines() if line.startswith("auto-tag: ")]
    assert len(tags) == 93
    assert all("Fish Fry" in line and line.endswith(": fish") for line in tags)


def dish(name: str, allergens: list[str]) -> SourceDish:
    return {
        "id": "D9999",
        "restaurant_id": "R001",
        "name": name,
        "veg_type": "nonveg",
        "jain_friendly": False,
        "spice_level": 1,
        "allergens": allergens,
        "price": 100,
        "prep_minutes": 10,
        "rating": Decimal("4.0"),
    }


@pytest.mark.parametrize(
    ("name", "tags"),
    [
        ("Grilled FISH", ["fish"]),
        ("Til Ladoo", ["sesame"]),
        ("Sesame Noodles", ["sesame"]),
        ("Lentil Soup", []),
        ("Fish in Sesame Sauce", ["fish", "sesame"]),
    ],
)
def test_names_reveal_only_fish_and_sesame(name: str, tags: list[str]) -> None:
    assert name_tags(dish(name, [])) == tags


def test_tags_add_to_declared_allergens() -> None:
    row = dish_row(dish("Fish Fry", ["Shellfish", "egg"]), "indian")
    assert row["allergens"] == ["crustaceans", "egg", "fish"]


def test_unknown_allergen_stops_the_load(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source = json.loads((DATASET / "dishes.json").read_text("utf-8"))
    source[0]["allergens"] = ["kiwi"]
    before = query("SELECT count(*) FROM dishes")
    real = json.loads
    monkeypatch.setattr(
        "seed.load_dataset.json.loads",
        lambda text, **kw: source if '"D0001"' in text else real(text, **kw),
    )

    assert unmapped_allergens(source) == [f"D0001 {source[0]['name']}: 'kiwi'"]
    with pytest.raises(ValueError, match="1 allergen values"):
        asyncio.run(main())
    assert "rejected allergen: D0001" in capsys.readouterr().out
    assert query("SELECT count(*) FROM dishes") == before
