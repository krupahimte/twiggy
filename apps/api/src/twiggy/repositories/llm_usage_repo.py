"""How many requests each language model provider got today."""

from datetime import UTC, datetime, timedelta, timezone

from redis.asyncio import Redis

from twiggy.db.redis import redis_errors

# Google starts a new day at midnight Pacific time. In summer this is an hour late, which is safe.
PACIFIC = timezone(timedelta(hours=-8))
KEEP = timedelta(days=2)
# One script, so simultaneous requests cannot all take the last one.
SCRIPT = """
local used = tonumber(redis.call('GET', KEYS[1]) or '0')
if used >= tonumber(ARGV[1]) then return 0 end
redis.call('SET', KEYS[1], used + 1, 'EX', ARGV[2])
return used + 1
"""


def until_tomorrow() -> int:
    """Seconds until the counters start again."""
    now = datetime.now(UTC).astimezone(PACIFIC)
    midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return int((midnight - now).total_seconds()) + 1


class LlmUsageRepo:
    def __init__(self, redis: Redis) -> None:
        self.script = redis.register_script(SCRIPT)

    async def take(self, provider: str, cap: int) -> int | None:
        """Count one request and return today's number, or None if `cap` was reached already."""
        day = datetime.now(UTC).astimezone(PACIFIC).date().isoformat()
        with redis_errors():
            used = await self.script(
                keys=[f"llm:daily:{provider}:{day}"], args=[cap, int(KEEP.total_seconds())]
            )
        return int(used) or None
