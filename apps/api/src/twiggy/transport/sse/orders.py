"""Live order status, as server-sent events: one long response that grows with each change."""

from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, Header
from fastapi.sse import EventSourceResponse, format_sse_event
from starlette.responses import Response

from twiggy.domain.errors import UpstreamError
from twiggy.services.order_service import OrderService
from twiggy.transport.auth import CurrentUser
from twiggy.transport.rest.orders import Orders
from twiggy.transport.sse.open_streams import user_stream
from twiggy_schemas.entities import OrderEvent
from twiggy_schemas.enums import OrderStatus
from twiggy_schemas.events import OrderCancelledEvent, OrderDeliveredEvent, StatusChangedEvent

router = APIRouter(prefix="/events")

log = structlog.stdlib.get_logger(__name__)


def _format(event: OrderEvent) -> bytes:
    data: StatusChangedEvent | OrderCancelledEvent | OrderDeliveredEvent
    match event.status:
        case OrderStatus.CANCELLED:
            name, data = "cancelled", OrderCancelledEvent(reason=event.note, at=event.at)
        case OrderStatus.DELIVERED:
            name, data = "delivered", OrderDeliveredEvent(at=event.at)
        case _:
            name, data = "status_changed", StatusChangedEvent(status=event.status, at=event.at)
    return format_sse_event(event=name, id=str(event.id), data_str=data.model_dump_json())


async def _stream(
    orders: OrderService, user_id: UUID, order_id: UUID, last: str | None
) -> AsyncIterator[bytes]:
    try:
        async for event in orders.follow(user_id, order_id, last):
            yield _format(event) if event else format_sse_event(comment="keep-alive")
    except UpstreamError:
        # The response has begun, so an error cannot be sent. The browser connects again.
        log.warning("order_stream_broken", order_id=str(order_id), exc_info=True)


@router.get("/orders/{order_id}", dependencies=[Depends(user_stream)])
async def follow(
    order_id: UUID,
    user: CurrentUser,
    orders: Orders,
    last_event_id: Annotated[str | None, Header()] = None,
) -> Response:
    if not await orders.has_news(user.id, order_id, last_event_id):
        # Browsers reconnect whenever a stream ends. This status is how to tell them to stop.
        return Response(status_code=204)
    return EventSourceResponse(
        _stream(orders, user.id, order_id, last_event_id),
        # Otherwise a proxy may hold events back until it has collected enough of them, for example
        # to compress them. The web app does that unless told not to.
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )
