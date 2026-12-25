"""Which order each request key was used for. Redis forgets a key after a day."""

from datetime import timedelta
from uuid import UUID

from redis.asyncio import Redis

from twiggy.db.redis import redis_errors

TTL = timedelta(hours=24)


def _key(user_id: UUID, key: str) -> str:
    return f"idempotency:{user_id}:{key}"


class IdempotencyRepo:
    def __init__(self, redis: Redis) -> None:
        self.redis = redis

    async def claim(self, user_id: UUID, key: str, purpose: str) -> bool:
        """Tie a key to one purpose. False if it is tied to another one already."""
        name = _key(user_id, key)
        with redis_errors():
            if await self.redis.set(name, purpose, nx=True, ex=TTL):
                return True
            # Gone in between means it just expired, so nothing else holds it.
            return await self.redis.get(name) in (None, purpose)

    async def release(self, user_id: UUID, key: str) -> None:
        with redis_errors():
            await self.redis.delete(_key(user_id, key))
