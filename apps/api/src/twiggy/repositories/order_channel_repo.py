"""Tells every server that an order changed, over Redis pub/sub."""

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
