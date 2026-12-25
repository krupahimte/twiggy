"""Which restaurants and dishes each filter finds, and in what order."""

from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest

from tests.catalog import dish, new_id, restaurant, store
from tests.helpers import Factory, as_app
from twiggy.domain.catalog import Position, RestaurantMatch
from twiggy.repositories.dish_repo import DishRepo
from twiggy.repositories.restaurant_repo import RestaurantRepo
from twiggy_schemas import entities
from twiggy_schemas.catalog import MenuQuery, RestaurantQuery

pytestmark = pytest.mark.usefixtures("app_login")


def search(city: str, **filters: Any) -> list[str]:
    query = RestaurantQuery(city=city, **filters)

    async def work(factory: Factory) -> list[RestaurantMatch]:
        return await RestaurantRepo(factory).search(query, None, 100)

    return [match.restaurant.name for match in as_app(work)]


def menu(restaurant_id: UUID, **filters: Any) -> list[str]:
    query = MenuQuery(**filters)

    async def work(factory: Factory) -> list[entities.Dish]:
        return await DishRepo(factory).menu(restaurant_id, query, None, 100)

    return [found.name for found in as_app(work)]


def test_each_restaurant_filter_and_all_together() -> None:
    town = f"Town {uuid4().hex}"
    dosa = restaurant("Dosa Corner", town, rating=Decimal("4.5"))
    wok = restaurant("Wok", town, cuisine="Chinese", rating=Decimal("3.9"))
    shut = restaurant("Shut", town, is_open=False, rating=Decimal("5.0"))
    both = restaurant("Both", town, rating=Decimal("3.0"), cuisines=["Thai", "Chinese"])
    store(
        [dosa, wok, shut, both, restaurant("Elsewhere", "Other")],
        [
            dish(wok["id"], "Paneer Chilli"),
            dish(both["id"], "Paneer Roll", is_available=False),
        ],
    )

    assert search(town) == ["Dosa Corner", "Wok", "Both"]
    assert search(town.upper()) == ["Dosa Corner", "Wok", "Both"]
    assert search(town, is_open=False) == ["Shut"]
    assert search(town, cuisine=["chinese"]) == ["Wok", "Both"]
    assert search(town, cuisine=["south_indian", "Thai"]) == ["Dosa Corner", "Both"]
    assert search(town, cuisine=[]) == ["Dosa Corner", "Wok", "Both"]
    # The limit itself counts, although 3.9 has no exact binary form.
    assert search(town, min_rating=3.9) == ["Dosa Corner", "Wok"]
    assert search(town, search="dosas") == ["Dosa Corner"]
    # The dish of the third restaurant is sold out.
    assert search(town, search="paneer") == ["Wok"]
    assert search(town, search="") == ["Dosa Corner", "Wok", "Both"]
    assert search(town, search="' & | ! :* (") == []
    assert search(town, cuisine=["chinese"], min_rating=3.5, search="paneer") == ["Wok"]
    assert search(town, cuisine=["thai"], min_rating=3.5) == []


def test_each_menu_filter_and_all_together() -> None:
    place = restaurant("Menu", "Pune")
    here = place["id"]
    store(
        [place],
        [
            dish(here, "Cheap veg", rating=Decimal("4.9"), price_paise=10000),
            dish(here, "Peanut veg", rating=Decimal("4.8"), allergens=["peanut", "dairy"]),
            dish(here, "Dear veg", rating=Decimal("4.7"), price_paise=20001),
            dish(here, "Chicken", rating=Decimal("4.6"), is_veg=False, is_eggetarian=False),
            dish(here, "Sold out", is_available=False),
        ],
    )
    here_id = new_id(place)

    assert menu(here_id) == ["Cheap veg", "Peanut veg", "Dear veg", "Chicken"]
    assert menu(here_id, is_veg=True) == ["Cheap veg", "Peanut veg", "Dear veg"]
    assert menu(here_id, is_veg=False) == ["Chicken"]
    assert menu(here_id, max_price_paise=20000) == ["Cheap veg", "Peanut veg", "Chicken"]
    assert menu(here_id, allergens_exclude=["soy", "peanut"]) == [
        "Cheap veg",
        "Dear veg",
        "Chicken",
    ]
    assert menu(here_id, is_veg=True, max_price_paise=20000, allergens_exclude=["dairy"]) == [
        "Cheap veg"
    ]
    assert menu(uuid4()) == []


def test_continuing_after_a_position_keeps_ties_apart() -> None:
    town = f"Town {uuid4().hex}"
    places = [restaurant(f"R{n}", town) for n in range(5)]
    dishes = [dish(places[0]["id"], f"D{n}") for n in range(5)]
    store(places, dishes)

    async def work(factory: Factory) -> None:
        repo, dish_repo = RestaurantRepo(factory), DishRepo(factory)
        ids = sorted((new_id(place) for place in places), reverse=True)
        after = Position(rating=Decimal("4.0"), id=ids[1])
        found = await repo.search(RestaurantQuery(city=town), after, 2)
        assert [match.restaurant.id for match in found] == ids[2:4]

        ids = sorted((new_id(each) for each in dishes), reverse=True)
        after = Position(rating=Decimal("4.0"), id=ids[1])
        page = await dish_repo.menu(new_id(places[0]), MenuQuery(), after, 2)
        assert [each.id for each in page] == ids[2:4]

    as_app(work)


def test_single_reads_return_domain_models() -> None:
    place, empty = restaurant("One", "Pune"), restaurant("No dishes", "Pune")
    sold_out = dish(place["id"], "Sold out", prep_time_min=99, is_available=False)
    store(
        [place, empty],
        [sold_out, *(dish(place["id"], "Vada", prep_time_min=n) for n in (10, 11, 15))],
    )

    async def work(factory: Factory) -> None:
        repo, dishes = RestaurantRepo(factory), DishRepo(factory)
        found = await repo.get(new_id(place))
        assert found is not None
        assert type(found.restaurant) is entities.Restaurant
        # The average of 10, 11 and 15. The sold-out dish does not count.
        assert found.prep_min == 12
        bare = await repo.get(new_id(empty))
        assert bare is not None and bare.prep_min is None
        assert await repo.get(uuid4()) is None

        one = await dishes.get(new_id(sold_out))
        assert type(one) is entities.Dish and not one.is_available
        assert await dishes.get(uuid4()) is None

    as_app(work)
