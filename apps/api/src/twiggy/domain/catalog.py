"""Restaurants in search results, places in a sorted list, and delivery times."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from math import asin, ceil, cos, radians, sin, sqrt
from typing import Annotated, Protocol, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from twiggy_schemas.common import Model
from twiggy_schemas.entities import Restaurant

MINUTES_PER_KM = 3
EARTH_RADIUS_KM = 6371


class Rated(Protocol):
    @property
    def id(self) -> UUID: ...
    @property
    def rating(self) -> float: ...


class Position(BaseModel):
    """Where an item stands in a list sorted by rating, then ID, both from high to low.

    The ID settles ties, so no two items share a position.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    rating: Annotated[Decimal, Field(ge=0, le=5, max_digits=2, decimal_places=1)]
    id: UUID

    @classmethod
    def of(cls, item: Rated) -> Self:
        # Through text, because Decimal(4.7) is 4.70000000000000017...
        return cls(rating=Decimal(str(item.rating)), id=item.id)


@dataclass(frozen=True)
class Slice[T]:
    """Part of a list. `next` is the position to continue after, or None at the end."""

    items: list[T]
    next: Position | None


def cut[T: Rated](items: Sequence[T], limit: int) -> Slice[T]:
    """Keep `limit` items. Pass at least one more, if there is one, to show that more follow."""
    kept = list(items[:limit])
    return Slice(kept, Position.of(kept[-1]) if len(items) > limit else None)


class RestaurantMatch(Model):
    restaurant: Restaurant
    # Average over the available dishes. None if there are none.
    prep_min: int | None


@dataclass(frozen=True)
class Point:
    lat: float
    lng: float


def distance_km(a: Point, b: Point) -> float:
    """Straight-line distance over the earth's surface (haversine formula)."""
    lat_a, lat_b = radians(a.lat), radians(b.lat)
    half_lat, half_lng = (lat_b - lat_a) / 2, radians(b.lng - a.lng) / 2
    h = sin(half_lat) ** 2 + cos(lat_a) * cos(lat_b) * sin(half_lng) ** 2
    return 2 * EARTH_RADIUS_KM * asin(sqrt(h))


def eta_minutes(prep_min: int, km: float) -> int:
    """Rounded up, so the estimate is never earlier than the formula says."""
    return ceil(prep_min + km * MINUTES_PER_KM)
