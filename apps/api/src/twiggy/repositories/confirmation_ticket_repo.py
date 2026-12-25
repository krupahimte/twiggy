"""Open confirmations in Redis, which forgets each one when its time is up."""

from datetime import datetime
from uuid import UUID

from redis.asyncio import Redis

from twiggy.db.redis import redis_errors
from twiggy.domain.order import Ticket


def _key(confirmation_id: UUID) -> str:
    return f"confirmation:{confirmation_id}"


class ConfirmationTicketRepo:
    def __init__(self, redis: Redis) -> None:
        self.redis = redis

    async def put(self, confirmation_id: UUID, ticket: Ticket, expires_at: datetime) -> None:
        with redis_errors():
            # Milliseconds. Whole seconds would end it before the time the user was told.
            await self.redis.set(_key(confirmation_id), ticket.model_dump_json(), pxat=expires_at)

    async def get(self, confirmation_id: UUID) -> Ticket | None:
        with redis_errors():
            raw = await self.redis.get(_key(confirmation_id))
        return None if raw is None else Ticket.model_validate_json(raw)

    async def drop(self, confirmation_id: UUID) -> None:
        with redis_errors():
            await self.redis.delete(_key(confirmation_id))
