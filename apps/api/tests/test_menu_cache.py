"""The menu cache saves queries, expires, and never stands in the way of an answer."""

import asyncio
from collections.abc import Awaitable, Callable
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from pydantic import SecretStr
from redis.asyncio import Redis
from sqlalchemy import update

from tests.catalog import dish, new_id, restaurant, store
from tests.helpers import REDIS_URL, Factory, as_app, open_redis
from twiggy.db.models import Dish
from twiggy.db.session import create_owner_engine
from twiggy.domain.errors import RestaurantNotFoundError
from twiggy.repositories.dish_repo import DishRepo
from twiggy.repositories.menu_cache_repo import MenuCacheRepo
from twiggy.repositories.profile_repo import ProfileRepo
from twiggy.repositories.restaurant_repo import RestaurantRepo
from twiggy.services.catalog_service import CatalogService
from twiggy_schemas.catalog import MenuQuery

pytestmark = pytest.mark.usefixtures("app_login")
PLAIN = MenuQuery()


def with_catalog(
    work: Callable[[CatalogService, Redis], Awaitable[None]], redis_url: str = REDIS_URL
) -> None:
    async def go(factory: Factory) -> None:
        async with open_redis(redis_url) as redis:
            service = CatalogService(
                RestaurantRepo(factory),
                DishRepo(factory),
                MenuCacheRepo(redis),
                ProfileRepo(factory, SecretStr("key")),
            )
            await work(service, redis)

    as_app(go)


def new_menu(dishes: int = 3) -> UUID:
    place = restaurant("Cached", "Pune")
    rows = [
        dish(place["id"], f"D{n}", rating=Decimal(n % 50) / 10, is_veg=n % 2 == 0)
        for n in range(dishes)
    ]
    store([place], rows)
    return new_id(place)


async def reprice(restaurant_id: UUID, paise: int) -> None:
    engine = create_owner_engine()
    async with engine.begin() as conn:
        await conn.execute(
            update(Dish).where(Dish.restaurant_id == restaurant_id).values(price_paise=paise)
        )
    await engine.dispose()


async def prices(catalog: CatalogService, restaurant_id: UUID, query: MenuQuery) -> set[int]:
    return {item.price_paise for item in (await catalog.menu(restaurant_id, query, None)).items}


def test_plain_menu_is_kept_for_a_minute_and_filters_skip_it() -> None:
    here = new_menu()

    async def work(catalog: CatalogService, redis: Redis) -> None:
        # Filters neither fill the cache nor read it.
        assert await prices(catalog, here, MenuQuery(is_veg=True)) == {20000}
        assert await redis.exists(f"menu:{here}") == 0
        assert await prices(catalog, here, PLAIN) == {20000}
        assert 0 < await redis.pttl(f"menu:{here}") <= 60_000

        await reprice(here, 30000)
        assert await prices(catalog, here, PLAIN) == {20000}
        for query in (
            MenuQuery(is_veg=True),
            MenuQuery(max_price_paise=99999),
            MenuQuery.model_validate({"allergens_exclude": "soy"}),
        ):
            assert await prices(catalog, here, query) == {30000}

        # Reading does not extend it, or a popular menu would never be refreshed.
        await redis.pexpire(f"menu:{here}", 50)
        assert await prices(catalog, here, PLAIN) == {20000}
        await asyncio.sleep(0.1)
        assert await prices(catalog, here, PLAIN) == {30000}

    with_catalog(work)


def test_pages_are_the_same_with_and_without_the_cache() -> None:
    here = new_menu(130)

    async def walk(catalog: CatalogService, limit: int) -> list[UUID]:
        found: list[UUID] = []
        after = None
        while True:
            part = await catalog.menu(here, MenuQuery(limit=limit), after)
            found += [item.id for item in part.items]
            after = part.next
            if after is None:
                return found

    async def work(catalog: CatalogService, redis: Redis) -> None:
        for limit in (1, 20, 100):
            await redis.delete(f"menu:{here}")
            cold, warm = await walk(catalog, limit), await walk(catalog, limit)
            assert cold == warm
            assert len(cold) == len(set(cold)) == 130

    with_catalog(work)


@pytest.mark.parametrize(("dishes", "sizes"), [(100, [100]), (101, [100, 1]), (102, [100, 2])])
def test_no_dish_is_lost_where_the_cached_part_ends(dishes: int, sizes: list[int]) -> None:
    here = new_menu(dishes)

    async def walk(catalog: CatalogService) -> list[list[UUID]]:
        query, found = MenuQuery(limit=100), []
        part = await catalog.menu(here, query, None)
        found.append([item.id for item in part.items])
        while part.next:
            part = await catalog.menu(here, query, part.next)
            found.append([item.id for item in part.items])
        return found

    async def work(catalog: CatalogService, redis: Redis) -> None:
        cold, warm = await walk(catalog), await walk(catalog)
        assert cold == warm
        assert [len(part) for part in cold] == sizes
        assert len({dish_id for part in cold for dish_id in part}) == dishes

    with_catalog(work)


def test_unreadable_entry_is_replaced() -> None:
    here = new_menu()

    async def work(catalog: CatalogService, redis: Redis) -> None:
        for junk in ("not json", '[{"id": 1}]'):
            await redis.set(f"menu:{here}", junk)
            assert await prices(catalog, here, PLAIN) == {20000}
            assert await redis.get(f"menu:{here}") != junk

    with_catalog(work)


def test_unknown_restaurants_are_not_cached() -> None:
    nobody = uuid4()

    async def work(catalog: CatalogService, redis: Redis) -> None:
        for _ in range(2):
            with pytest.raises(RestaurantNotFoundError):
                await catalog.menu(nobody, PLAIN, None)
        assert await redis.exists(f"menu:{nobody}") == 0

    with_catalog(work)


def test_menu_comes_from_postgres_while_redis_is_down() -> None:
    here = new_menu()

    async def work(catalog: CatalogService, redis: Redis) -> None:
        assert await prices(catalog, here, PLAIN) == {20000}

    # Nothing listens on port 1.
    with_catalog(work, "redis://127.0.0.1:1/0")
