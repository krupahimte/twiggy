"""When each order takes its next step, as a sorted set in Redis.

Only a reminder. Postgres decides whether a step is really due, so a reminder that is lost, late
or doubled does no harm.
"""

from dataclasses import dataclass
from datetime import timedelta
from math import ceil
from uuid import UUID

from redis.asyncio import Redis

from twiggy.db.redis import redis_errors

KEY = "orders:due"
BATCH = 20
# A worker that dies loses its orders to the next one after this long.
LEASE = timedelta(seconds=30)

# Scripts, so that they use the clock of Redis, because servers may disagree.
NOW = """
local time = redis.call('TIME')
local now = time[1] * 1000 + math.floor(time[2] / 1000)
"""
ADD = NOW + "return redis.call('ZADD', KEYS[1], 'NX', now + ARGV[2], ARGV[1])"
MOVE = NOW + "return redis.call('ZADD', KEYS[1], now + ARGV[2], ARGV[1])"
# Taking an order moves it into the future at once, so two workers rarely take the same one.
CLAIM = (
    NOW
    + """
local due = redis.call('ZRANGEBYSCORE', KEYS[1], '-inf', now, 'LIMIT', 0, ARGV[1])
for _, member in ipairs(due) do
    redis.call('ZADD', KEYS[1], now + ARGV[2], member)
end
local first = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')[2]
return {due, first and first - now or -1}
"""
)


@dataclass(frozen=True)
class Claim:
    # Pairs of user and order.
    due: list[tuple[UUID, UUID]]
    # How long until the next one is due. None if nothing is waiting.
    next: timedelta | None


def _ms(delay: timedelta) -> int:
    return max(0, ceil(delay.total_seconds() * 1000))


class OrderScheduleRepo:
    def __init__(self, redis: Redis) -> None:
        self.redis = redis
        self._add = redis.register_script(ADD)
        self._move = redis.register_script(MOVE)
        self._claim = redis.register_script(CLAIM)

    async def add(self, user_id: UUID, order_id: UUID, delay: timedelta) -> None:
        """Schedule an order, unless it is scheduled already."""
        with redis_errors():
            await self._add(keys=[KEY], args=[f"{user_id}:{order_id}", _ms(delay)])

    async def move(self, user_id: UUID, order_id: UUID, delay: timedelta) -> None:
        with redis_errors():
            await self._move(keys=[KEY], args=[f"{user_id}:{order_id}", _ms(delay)])

    async def remove(self, user_id: UUID, order_id: UUID) -> None:
        with redis_errors():
            await self.redis.zrem(KEY, f"{user_id}:{order_id}")

    async def claim(self) -> Claim:
        """Take the orders that are due."""
        with redis_errors():
            members, wait_ms = await self._claim(keys=[KEY], args=[BATCH, _ms(LEASE)])
        pairs = [member.split(":") for member in members]
        return Claim(
            due=[(UUID(user_id), UUID(order_id)) for user_id, order_id in pairs],
            next=None if wait_ms < 0 else timedelta(milliseconds=wait_ms),
        )
