"""Restaurants and dishes."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, Field, StringConstraints

from twiggy_schemas.common import (
    INT4_MAX,
    Allergen,
    CommaList,
    Model,
    Name,
    Page,
    PageQuery,
    Paise,
    Rating,
    SpiceLevel,
    storable,
)

ClockTime = Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]
SearchText = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=128), AfterValidator(storable)
]


class RestaurantQuery(PageQuery):
    city: Name
    cuisine: CommaList[Name] | None = None
    is_open: bool = True
    min_rating: Rating | None = None
    max_eta_minutes: int | None = Field(default=None, ge=1, le=INT4_MAX)
    search: SearchText | None = None
    include: Literal["description"] | None = None


class MenuQuery(PageQuery):
    is_veg: bool | None = None
    max_price_paise: int | None = Field(default=None, ge=0, le=INT4_MAX)
    allergens_exclude: CommaList[Allergen] | None = None


class RestaurantRef(Model):
    id: UUID
    name: str


class OpenHours(Model):
    """Local time. A close earlier than the open means it closes after midnight."""

    open: ClockTime
    close: ClockTime


class RestaurantSummary(Model):
    """One search result. `description` is present only when asked for.

    Inferred: id, name, cuisine, cuisines, city, rating, is_open, and eta_minutes, which is
    null when there is no delivery location to measure from.
    """

    id: UUID
    name: str
    cuisine: str
    cuisines: list[str]
    city: str
    rating: Rating
    is_open: bool
    eta_minutes: int | None
    description: str | None = None


class RestaurantDetail(Model):
    """One restaurant in full.

    Inferred: every field except open_hours.
    """

    id: UUID
    name: str
    cuisine: str
    cuisines: list[str]
    city: str
    lat: float
    lng: float
    rating: Rating
    is_open: bool
    eta_minutes: int | None
    open_hours: OpenHours | None
    description: str | None


class DishResponse(Model):
    """One dish, in a menu or on its own.

    Inferred: every field.
    """

    id: UUID
    restaurant_id: UUID
    name: str
    description: str | None
    cuisine: str
    is_veg: bool
    is_jain: bool
    is_eggetarian: bool
    spice_level: SpiceLevel
    allergens: list[Allergen]
    price_paise: Paise
    prep_time_min: int
    rating: Rating
    is_available: bool


class RestaurantPage(Page[RestaurantSummary]):
    pass


class DishPage(Page[DishResponse]):
    pass
