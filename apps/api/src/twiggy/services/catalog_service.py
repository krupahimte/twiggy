"""Finding restaurants and dishes."""

from uuid import UUID

import structlog

from twiggy.domain.catalog import (
    Point,
    Position,
    RestaurantMatch,
    Slice,
    cut,
    distance_km,
    eta_minutes,
)
from twiggy.domain.errors import (
    DishNotFoundError,
    RedisUnavailableError,
    RestaurantNotFoundError,
)
from twiggy.repositories.dish_repo import DishRepo
from twiggy.repositories.menu_cache_repo import MenuCacheRepo
from twiggy.repositories.profile_repo import ProfileRepo
from twiggy.repositories.restaurant_repo import RestaurantRepo
from twiggy_schemas.catalog import (
    DishResponse,
    MenuQuery,
    RestaurantDetail,
    RestaurantQuery,
    RestaurantSummary,
)
from twiggy_schemas.entities import Dish

# The longest page is 100, and one more shows whether another page follows.
CACHED_DISHES = 101

log = structlog.stdlib.get_logger(__name__)


def _eta(match: RestaurantMatch, home: Point | None) -> int | None:
    if home is None or match.prep_min is None:
        return None
    place = Point(float(match.restaurant.lat), float(match.restaurant.lng))
    return eta_minutes(match.prep_min, distance_km(place, home))


def _summary(match: RestaurantMatch, eta: int | None, described: bool) -> RestaurantSummary:
    # Descriptions can hold instructions aimed at an AI, so they are left out unless asked for.
    # Left out means never set: the route drops unset fields.
    skipped = {"eta_minutes"} if described else {"eta_minutes", "description"}
    fields = set(RestaurantSummary.model_fields) - skipped
    return RestaurantSummary(**match.restaurant.model_dump(include=fields), eta_minutes=eta)


class CatalogService:
    def __init__(
        self,
        restaurants: RestaurantRepo,
        dishes: DishRepo,
        menus: MenuCacheRepo,
        profiles: ProfileRepo,
    ) -> None:
        self.restaurants = restaurants
        self.dishes = dishes
        self.menus = menus
        self.profiles = profiles

    async def search(
        self, user_id: UUID, query: RestaurantQuery, after: Position | None
    ) -> Slice[RestaurantSummary]:
        """List matching restaurants. Delivery times are measured to this user's address."""
        home = await self._home(user_id)
        longest = query.max_eta_minutes
        if longest is not None and home is None:
            # Every delivery time is unknown, so none is known to be short enough.
            return Slice([], None)
        found: list[RestaurantSummary] = []
        while len(found) <= query.limit:
            batch = await self.restaurants.search(query, after, query.limit + 1)
            for match in batch:
                eta = _eta(match, home)
                if longest is None or (eta is not None and eta <= longest):
                    found.append(_summary(match, eta, query.include == "description"))
            if len(batch) <= query.limit:
                break
            # Some were too far away, so read on until the page is full or nothing is left.
            after = Position.of(batch[-1].restaurant)
        return cut(found, query.limit)

    async def restaurant(self, user_id: UUID, restaurant_id: UUID) -> RestaurantDetail:
        match = await self.restaurants.get(restaurant_id)
        if match is None:
            raise RestaurantNotFoundError
        return RestaurantDetail(
            **match.restaurant.model_dump(exclude={"meta"}),
            eta_minutes=_eta(match, await self._home(user_id)),
        )

    async def menu(
        self, restaurant_id: UUID, query: MenuQuery, after: Position | None
    ) -> Slice[DishResponse]:
        """List what can be ordered, also while the restaurant is closed.

        Can be a minute old. Anything that decides on an order must read the dish itself.
        """
        # Only the start of the plain menu is cached, so there is one entry per restaurant.
        # Callers could otherwise fill Redis, which also holds the sessions, with odd filters.
        filters = query.model_dump(exclude={"cursor", "limit"}, exclude_none=True)
        if after or filters:
            dishes = await self.dishes.menu(restaurant_id, query, after, query.limit + 1)
        else:
            dishes = await self._first_dishes(restaurant_id)
        if not dishes and await self.restaurants.get(restaurant_id) is None:
            raise RestaurantNotFoundError
        return cut(
            [DishResponse.model_validate(dish) for dish in dishes[: query.limit + 1]], query.limit
        )

    async def dish(self, dish_id: UUID) -> DishResponse:
        dish = await self.dishes.get(dish_id)
        if dish is None:
            raise DishNotFoundError
        return DishResponse.model_validate(dish)

    async def _first_dishes(self, restaurant_id: UUID) -> list[Dish]:
        try:
            cached = await self.menus.get(restaurant_id)
        except RedisUnavailableError:
            log.warning("menu_cache_unavailable", exc_info=True)
            return await self.dishes.menu(restaurant_id, MenuQuery(), None, CACHED_DISHES)
        if cached is not None:
            return cached
        dishes = await self.dishes.menu(restaurant_id, MenuQuery(), None, CACHED_DISHES)
        # An empty menu is not kept, because the restaurant may not exist.
        if dishes:
            try:
                await self.menus.put(restaurant_id, dishes)
            except RedisUnavailableError:
                log.warning("menu_cache_unavailable", exc_info=True)
        return dishes

    async def _home(self, user_id: UUID) -> Point | None:
        profile = await self.profiles.get(user_id)
        if profile is None or profile.lat is None or profile.lng is None:
            return None
        return Point(float(profile.lat), float(profile.lng))
