"""Restaurants. The same for every user, so no query here sets one."""

from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    Integer,
    ScalarSelect,
    cast,
    exists,
    func,
    or_,
    select,
    tuple_,
)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from twiggy.db.models import Dish, Restaurant
from twiggy.db.session import transaction
from twiggy.domain.catalog import Position, RestaurantMatch
from twiggy_schemas import entities
from twiggy_schemas.catalog import RestaurantQuery


def _average_prep() -> ScalarSelect[int | None]:
    return (
        select(cast(func.round(func.avg(Dish.prep_time_min)), Integer))
        .where(Dish.restaurant_id == Restaurant.id, Dish.is_available)
        .scalar_subquery()
    )


def _serves(cuisines: list[str]) -> ColumnElement[bool]:
    """Match any of the cuisines, where `south_indian` also means "South Indian"."""
    wanted = [name.lower().replace("_", " ") for name in cuisines]
    served = func.unnest(Restaurant.cuisines).column_valued("served")
    return exists(select(1).where(func.lower(served).in_(wanted)))


def _mentions(search: str) -> ColumnElement[bool]:
    """Match the restaurant itself, or a dish that can be ordered there."""
    words = func.websearch_to_tsquery("english", search)
    dish = select(1).where(
        Dish.restaurant_id == Restaurant.id, Dish.is_available, Dish.tsv.bool_op("@@")(words)
    )
    return or_(Restaurant.tsv.bool_op("@@")(words), exists(dish))


def _filters(query: RestaurantQuery) -> list[ColumnElement[bool]]:
    """Every filter except the delivery time, which depends on where the user is."""
    found = [
        # People type their city in the profile, so "pune" must find "Pune".
        func.lower(Restaurant.city) == query.city.lower(),
        Restaurant.is_open.is_(query.is_open),
    ]
    if query.cuisine:
        found.append(_serves(query.cuisine))
    if query.min_rating is not None:
        found.append(Restaurant.rating >= query.min_rating)
    if query.search:
        found.append(_mentions(query.search))
    return found


class RestaurantRepo:
    def __init__(self, factory: async_sessionmaker[AsyncSession]) -> None:
        self.factory = factory

    async def search(
        self, query: RestaurantQuery, after: Position | None, limit: int
    ) -> list[RestaurantMatch]:
        """List matches from the best rating down. `query.max_eta_minutes` is not applied."""
        stmt = (
            select(Restaurant, _average_prep())
            .where(*_filters(query))
            .order_by(Restaurant.rating.desc(), Restaurant.id.desc())
            .limit(limit)
        )
        if after:
            place = tuple_(Restaurant.rating, Restaurant.id)
            stmt = stmt.where(place < (after.rating, after.id))
        async with transaction(self.factory) as session:
            rows = await session.execute(stmt)
            return [self._match(row, prep) for row, prep in rows]

    async def get(self, restaurant_id: UUID) -> RestaurantMatch | None:
        stmt = select(Restaurant, _average_prep()).where(Restaurant.id == restaurant_id)
        async with transaction(self.factory) as session:
            found = (await session.execute(stmt)).one_or_none()
            return None if found is None else self._match(*found)

    @staticmethod
    def _match(row: Restaurant, prep: int | None) -> RestaurantMatch:
        return RestaurantMatch(restaurant=entities.Restaurant.model_validate(row), prep_min=prep)
