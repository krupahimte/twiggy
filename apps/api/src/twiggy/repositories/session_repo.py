"""Web sessions in Redis. Losing one only signs that browser out."""

import secrets
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import UUID

from pydantic import SecretStr
from redis.asyncio import Redis

from twiggy.db.redis import redis_errors
from twiggy.domain.session import Session

TTL = timedelta(days=7)


def _key(session_id: SecretStr) -> str:
    # Hashed, so reading Redis does not give anyone a working cookie. The ID is random, so a
    # fast hash is enough.
    return f"session:{sha256(session_id.get_secret_value().encode()).hexdigest()}"


class SessionRepo:
    def __init__(self, redis: Redis) -> None:
        self.redis = redis

    async def create(self, user_id: UUID) -> SecretStr:
        """Store a new session and return its raw ID, which is not kept anywhere."""
        session_id = SecretStr(secrets.token_urlsafe(32))
        session = Session(user_id=user_id, created_at=datetime.now(UTC))
        with redis_errors():
            await self.redis.set(_key(session_id), session.model_dump_json(), ex=TTL)
        return session_id

    async def get(self, session_id: SecretStr) -> Session | None:
        """Read a session and restart its expiry, in one command so it cannot expire between."""
        with redis_errors():
            raw = await self.redis.getex(_key(session_id), ex=TTL)
        return None if raw is None else Session.model_validate_json(raw)

    async def delete(self, session_id: SecretStr) -> None:
        with redis_errors():
            await self.redis.delete(_key(session_id))
