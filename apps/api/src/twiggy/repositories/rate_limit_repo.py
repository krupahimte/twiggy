"""Sliding-window request counts in Redis."""

from math import ceil
from uuid import uuid4

from redis.asyncio import Redis

from twiggy.db.redis import redis_errors
from twiggy.domain.rate_limit import Limit, Usage

# One script, so simultaneous requests cannot all see the last free slot. It uses the clock of
# Redis, because servers may disagree. A refused request is not added, so waiting always helps.
SCRIPT = """
local time = redis.call('TIME')
local now = time[1] * 1000 + math.floor(time[2] / 1000)
local window, limit = tonumber(ARGV[1]), tonumber(ARGV[2])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - window)
local used = redis.call('ZCARD', KEYS[1])
local allowed = 0
if used < limit then
    allowed, used = 1, used + 1
    redis.call('ZADD', KEYS[1], now, ARGV[3])
    redis.call('PEXPIRE', KEYS[1], window)
end
local oldest = tonumber(redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')[2])
return {allowed, used, oldest + window, oldest + window - now}
"""


class RateLimitRepo:
    def __init__(self, redis: Redis) -> None:
        self.script = redis.register_script(SCRIPT)

    async def hit(self, limit: Limit, subject: str) -> Usage:
        """Count one request by `subject`, unless the limit is already used up."""
        window_ms = int(limit.window.total_seconds() * 1000)
        with redis_errors():
            allowed, used, reset_ms, wait_ms = await self.script(
                keys=[f"ratelimit:{limit.name}:{subject}"],
                args=[window_ms, limit.requests, uuid4().hex],
            )
        return Usage(
            allowed=bool(allowed),
            limit=limit.requests,
            remaining=limit.requests - used,
            reset_at=ceil(reset_ms / 1000),
            retry_after=max(1, ceil(wait_ms / 1000)),
        )
