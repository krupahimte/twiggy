"""Tells every server what changed in a group, over Redis pub/sub."""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import timedelta
from uuid import UUID

from pydantic import BaseModel
from redis.asyncio import Redis

from twiggy.db.redis import redis_errors


class GroupNews(BaseModel):
    """What everyone in the group gets. The data is an event's JSON."""

    event: str
    data: str


def _channel(group_id: UUID) -> str:
    return f"pubsub:group:{group_id}"


class GroupChannelRepo:
    def __init__(self, redis: Redis) -> None:
        self.redis = redis

    async def publish(self, group_id: UUID, news: GroupNews) -> None:
        with redis_errors():
            await self.redis.publish(_channel(group_id), news.model_dump_json())

    @asynccontextmanager
    async def listen(
        self, group_id: UUID
    ) -> AsyncIterator[Callable[[timedelta], Awaitable[GroupNews | None]]]:
        """Yield a function that waits for the next news. It returns None if none came."""
        async with self.redis.pubsub(ignore_subscribe_messages=True) as pubsub:
            with redis_errors():
                await pubsub.subscribe(_channel(group_id))
                # Redis has confirmed once this returns. Earlier news could still be missed.
                await pubsub.get_message(timeout=2)

            async def news(timeout: timedelta) -> GroupNews | None:
                with redis_errors():
                    message = await pubsub.get_message(timeout=timeout.total_seconds())
                return GroupNews.model_validate_json(message["data"]) if message else None

            yield news
