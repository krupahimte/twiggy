"""Tells every server that an order changed, over Redis pub/sub."""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import timedelta
from uuid import UUID

from redis.asyncio import Redis

from twiggy.db.redis import redis_errors
from twiggy_schemas.enums import OrderStatus


def _channel(order_id: UUID) -> str:
    return f"order:{order_id}"


class OrderChannelRepo:
    def __init__(self, redis: Redis) -> None:
        self.redis = redis

    async def publish(self, order_id: UUID, status: OrderStatus) -> None:
        """Announce a change. Listeners read the details from Postgres."""
        with redis_errors():
            await self.redis.publish(_channel(order_id), status.value)

    @asynccontextmanager
    async def listen(self, order_id: UUID) -> AsyncIterator[Callable[[timedelta], Awaitable[bool]]]:
        """Yield a function that waits for the next change. It returns False if none came."""
        async with self.redis.pubsub() as pubsub:
            with redis_errors():
                await pubsub.subscribe(_channel(order_id))
                # Redis has confirmed once this returns. Earlier changes could still be missed.
                await pubsub.get_message(timeout=2)

            async def changed(timeout: timedelta) -> bool:
                with redis_errors():
                    return await pubsub.get_message(timeout=timeout.total_seconds()) is not None

            yield changed
