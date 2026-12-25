"""Redis client."""

from collections.abc import Iterator
from contextlib import contextmanager

from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import ExponentialBackoff
from redis.exceptions import RedisError

from twiggy.domain.errors import RedisUnavailableError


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


@contextmanager
def redis_errors() -> Iterator[None]:
    """Turn any Redis failure into the error callers know."""
    try:
        yield
    except RedisError as exc:
        raise RedisUnavailableError from exc
