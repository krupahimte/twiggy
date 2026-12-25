"""Finding restaurants and dishes."""

from uuid import UUID

from twiggy.domain.catalog import (
    Point,
    Position,
    RestaurantMatch,
    Slice,
    cut,
    distance_km,
    eta_minutes,
)
from twiggy.domain.errors import DishNotFoundError, RestaurantNotFoundError
from twiggy.repositories.dish_repo import DishRepo
from twiggy.repositories.profile_repo import ProfileRepo
from twiggy.repositories.restaurant_repo import RestaurantRepo
from twiggy_schemas.catalog import (
    DishResponse,
    MenuQuery,
    RestaurantDetail,
    RestaurantQuery,
    RestaurantSummary,
)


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
        self, restaurants: RestaurantRepo, dishes: DishRepo, profiles: ProfileRepo
    ) -> None:
        self.restaurants = restaurants
        self.dishes = dishes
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
        """List what can be ordered, also while the restaurant is closed."""
        dishes = await self.dishes.menu(restaurant_id, query, after, query.limit + 1)
        if not dishes and await self.restaurants.get(restaurant_id) is None:
            raise RestaurantNotFoundError
        return cut([DishResponse.model_validate(dish) for dish in dishes], query.limit)

    async def dish(self, dish_id: UUID) -> DishResponse:
        dish = await self.dishes.get(dish_id)
        if dish is None:
            raise DishNotFoundError
        return DishResponse.model_validate(dish)

    async def _home(self, user_id: UUID) -> Point | None:
        profile = await self.profiles.get(user_id)
        if profile is None or profile.lat is None or profile.lng is None:
            return None
        return Point(float(profile.lat), float(profile.lng))
