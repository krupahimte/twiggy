"""Recently read menus in Redis. Losing one only costs a database query."""

from datetime import timedelta
from uuid import UUID

from pydantic import TypeAdapter, ValidationError
from redis.asyncio import Redis

from twiggy.db.redis import redis_errors
from twiggy_schemas.entities import Dish

TTL = timedelta(seconds=60)
DISHES = TypeAdapter(list[Dish])


def _key(restaurant_id: UUID) -> str:
    return f"menu:{restaurant_id}"


class MenuCacheRepo:
    def __init__(self, redis: Redis) -> None:
        self.redis = redis

    async def get(self, restaurant_id: UUID) -> list[Dish] | None:
        with redis_errors():
            raw = await self.redis.get(_key(restaurant_id))
        if raw is None:
            return None
        try:
            return DISHES.validate_json(raw)
        except ValidationError:
            # Written by a version of the app with other dish fields. It expires within a minute.
            return None

    async def put(self, restaurant_id: UUID, dishes: list[Dish]) -> None:
        with redis_errors():
            await self.redis.set(_key(restaurant_id), DISHES.dump_json(dishes), ex=TTL)
