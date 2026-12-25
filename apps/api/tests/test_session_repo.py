"""Web sessions, against a real Redis."""

import asyncio
import base64
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

from pydantic import SecretStr
from redis.asyncio import Redis
from redis.exceptions import RedisError

from tests.helpers import REDIS_URL, open_redis
from twiggy.domain.errors import RedisUnavailableError
from twiggy.repositories.session_repo import SessionRepo

WEEK = 7 * 24 * 60 * 60


def run[T](work: Callable[[SessionRepo, Redis], Awaitable[T]], url: str = REDIS_URL) -> T:
    async def go() -> T:
        async with open_redis(url) as redis:
            return await work(SessionRepo(redis), redis)

    return asyncio.run(go())


def key(session_id: SecretStr) -> str:
    return "session:" + sha256(session_id.get_secret_value().encode()).hexdigest()


def test_session_round_trip() -> None:
    user = uuid4()

    async def work(sessions: SessionRepo, _: Redis) -> None:
        first, second = await sessions.create(user), await sessions.create(user)
        assert first != second
        assert len(base64.urlsafe_b64decode(first.get_secret_value() + "=")) == 32
        found = await sessions.get(first)
        assert found is not None
        assert found.user_id == user
        assert datetime.now(UTC) - found.created_at < timedelta(minutes=1)

    run(work)


def test_the_raw_id_is_not_stored_and_the_key_is_not_a_login() -> None:
    async def work(sessions: SessionRepo, redis: Redis) -> None:
        session_id = await sessions.create(uuid4())
        raw = session_id.get_secret_value()
        stored = await redis.get(key(session_id))
        assert stored is not None
        assert raw not in stored
        assert await redis.exists(f"session:{raw}") == 0
        stolen = key(session_id).removeprefix("session:")
        assert await sessions.get(SecretStr(stolen)) is None
        assert raw not in repr(session_id)

    run(work)


def test_each_read_restarts_the_seven_days() -> None:
    async def work(sessions: SessionRepo, redis: Redis) -> tuple[int, int, int]:
        session_id = await sessions.create(uuid4())
        new = await redis.ttl(key(session_id))
        await redis.expire(key(session_id), 100)
        before = await redis.ttl(key(session_id))
        await sessions.get(session_id)
        return new, before, await redis.ttl(key(session_id))

    new, before, after = run(work)
    assert WEEK - 5 <= new <= WEEK
    assert before <= 100
    assert WEEK - 5 <= after <= WEEK


def test_expired_unknown_and_deleted_sessions_are_gone() -> None:
    async def work(sessions: SessionRepo, redis: Redis) -> None:
        expired, deleted = await sessions.create(uuid4()), await sessions.create(uuid4())
        await redis.pexpire(key(expired), 1)
        await asyncio.sleep(0.05)
        await sessions.delete(deleted)
        for session_id in (expired, deleted, SecretStr("made-up")):
            assert await sessions.get(session_id) is None
            assert await redis.exists(key(session_id)) == 0
        await sessions.delete(deleted)

    run(work)


def test_unreachable_redis_is_a_typed_error() -> None:
    async def work(sessions: SessionRepo, _: Redis) -> list[object]:
        session_id = SecretStr("x")
        # Together, because each one waits for a timeout and a retry.
        return list(
            await asyncio.gather(
                sessions.create(uuid4()),
                sessions.get(session_id),
                sessions.delete(session_id),
                return_exceptions=True,
            )
        )

    # Nothing listens on port 1.
    errors = run(work, "redis://127.0.0.1:1/0")
    assert len(errors) == 3
    for error in errors:
        assert isinstance(error, RedisUnavailableError)
        assert error.status == 502
        assert isinstance(error.__cause__, RedisError)
