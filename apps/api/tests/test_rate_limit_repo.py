"""Sliding-window counts, against a real Redis."""

import asyncio
import time
from collections.abc import Awaitable, Callable
from datetime import timedelta
from uuid import uuid4

import pytest

from tests.helpers import REDIS_URL, open_redis
from twiggy.domain.errors import RedisUnavailableError
from twiggy.domain.rate_limit import Limit
from twiggy.repositories.rate_limit_repo import RateLimitRepo

MINUTE = Limit("test", requests=3, window=timedelta(minutes=1))


def run[T](work: Callable[[RateLimitRepo, str], Awaitable[T]], url: str = REDIS_URL) -> T:
    async def go() -> T:
        async with open_redis(url) as redis:
            return await work(RateLimitRepo(redis), uuid4().hex)

    return asyncio.run(go())


def test_counts_down_then_refuses() -> None:
    async def work(repo: RateLimitRepo, who: str) -> None:
        seen = [await repo.hit(MINUTE, who) for _ in range(5)]
        assert [u.allowed for u in seen] == [True, True, True, False, False]
        assert [u.remaining for u in seen] == [2, 1, 0, 0, 0]
        for usage in seen:
            assert usage.limit == 3
            assert 58 <= usage.retry_after <= 60
            assert abs(usage.reset_at - time.time() - 60) < 5

    run(work)


def test_callers_and_limits_are_counted_apart() -> None:
    async def work(repo: RateLimitRepo, who: str) -> None:
        for _ in range(4):
            await repo.hit(MINUTE, who)
        assert (await repo.hit(MINUTE, who + "-other")).allowed
        assert (await repo.hit(Limit("test-2", 3, MINUTE.window), who)).allowed

    run(work)


def test_simultaneous_requests_cannot_exceed_the_limit() -> None:
    async def work(repo: RateLimitRepo, who: str) -> int:
        limit = Limit("test", 10, MINUTE.window)
        return sum(
            u.allowed for u in await asyncio.gather(*(repo.hit(limit, who) for _ in range(40)))
        )

    assert run(work) == 10


def test_window_slides_and_refused_requests_do_not_extend_it() -> None:
    limit = Limit("test", requests=2, window=timedelta(seconds=1))

    async def work(repo: RateLimitRepo, who: str) -> list[bool]:
        seen = [(await repo.hit(limit, who)).allowed]
        await asyncio.sleep(0.6)
        seen.append((await repo.hit(limit, who)).allowed)
        seen.append((await repo.hit(limit, who)).allowed)
        # The first request is now over a second old, the second is not.
        await asyncio.sleep(0.5)
        seen.append((await repo.hit(limit, who)).allowed)
        seen.append((await repo.hit(limit, who)).allowed)
        return seen

    assert run(work) == [True, True, False, True, False]


def test_counts_disappear_by_themselves() -> None:
    async def go() -> None:
        async with open_redis() as redis:
            who = uuid4().hex
            await RateLimitRepo(redis).hit(MINUTE, who)
            assert 0 < await redis.pttl(f"ratelimit:test:{who}") <= 60_000

    asyncio.run(go())


def test_unreachable_redis_refuses_instead_of_allowing() -> None:
    async def work(repo: RateLimitRepo, who: str) -> None:
        with pytest.raises(RedisUnavailableError):
            await repo.hit(MINUTE, who)

    # Nothing listens on port 1.
    run(work, "redis://127.0.0.1:1/0")
