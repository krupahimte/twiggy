"""Delivery times, and cutting a sorted list into slices."""

from decimal import Decimal
from uuid import UUID

import pytest

from twiggy.domain.catalog import Point, Position, cut, distance_km, eta_minutes
from twiggy_schemas.entities import Dish

KORAMANGALA = Point(12.9352, 77.6245)
INDIRANAGAR = Point(12.9719, 77.6412)


def dish(number: int, rating: float = 4.7) -> Dish:
    return Dish(
        id=UUID(int=number),
        restaurant_id=UUID(int=0),
        name="Idli",
        description=None,
        cuisine="South Indian",
        is_veg=True,
        is_jain=False,
        is_eggetarian=True,
        spice_level=1,
        allergens=[],
        price_paise=5000,
        prep_time_min=10,
        rating=rating,
        is_available=True,
    )


@pytest.mark.parametrize(
    ("prep", "km", "minutes"), [(10, 0, 10), (10, 2, 16), (18, 4.5, 32), (10, 0.01, 11), (0, 1, 3)]
)
def test_eta_is_prep_time_plus_three_minutes_per_km(prep: int, km: float, minutes: int) -> None:
    assert eta_minutes(prep, km) == minutes


def test_distance() -> None:
    assert distance_km(KORAMANGALA, KORAMANGALA) == 0
    assert distance_km(KORAMANGALA, INDIRANAGAR) == distance_km(INDIRANAGAR, KORAMANGALA)
    assert distance_km(KORAMANGALA, INDIRANAGAR) == pytest.approx(4.46, abs=0.02)
    # One degree of latitude is about 111 km everywhere.
    assert distance_km(Point(0, 0), Point(1, 0)) == pytest.approx(111.2, abs=0.1)


def test_cut_points_at_the_last_kept_item_only_when_more_follow() -> None:
    dishes = [dish(3), dish(2), dish(1)]
    assert cut(dishes, 2).items == dishes[:2]
    assert cut(dishes, 2).next == Position(rating=Decimal("4.7"), id=UUID(int=2))
    assert cut(dishes, 3).items == dishes
    assert cut(dishes, 3).next is None
    assert cut([], 3).next is None
