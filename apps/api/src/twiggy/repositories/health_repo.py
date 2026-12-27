"""Whether Postgres and Redis answer at all."""

from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from twiggy.db.redis import redis_errors
from twiggy.db.session import transaction


class HealthRepo:
    def __init__(self, factory: async_sessionmaker[AsyncSession], redis: Redis) -> None:
        self.factory = factory
        self.redis = redis

    async def ask_postgres(self) -> None:
        async with transaction(self.factory) as session:
            await session.execute(select(1))

    async def ask_redis(self) -> None:
        with redis_errors():
            await self.redis.get("health")
