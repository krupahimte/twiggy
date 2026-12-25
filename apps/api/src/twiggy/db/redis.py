"""Redis client."""

from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import ExponentialBackoff


def create_redis(url: str) -> Redis:
    # Hosted Redis drops idle connections, so one retry. Short timeouts, because every
    # signed-in request waits for this.
    return Redis.from_url(
        url,
        decode_responses=True,
        socket_connect_timeout=2,
        socket_timeout=2,
        retry=Retry(ExponentialBackoff(), 1),
    )
