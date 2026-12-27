"""What happens in a group, live, for everyone in it.

Nothing here can be sent again after a lost connection. Whoever connects reads the group once, and
from then on applies the events.
"""

from collections.abc import AsyncIterator
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends
from fastapi.sse import EventSourceResponse, format_sse_event
from starlette.responses import Response

from twiggy.domain.errors import TwiggyError
from twiggy.repositories.group_channel_repo import GroupNews
from twiggy.transport.guest import GroupCaller
from twiggy.transport.rest.groups import Groups
from twiggy.transport.sse.open_streams import group_stream

router = APIRouter(prefix="/events")

log = structlog.stdlib.get_logger(__name__)


async def _stream(news: AsyncIterator[GroupNews | None], group_id: UUID) -> AsyncIterator[bytes]:
    yield format_sse_event(comment="listening")
    try:
        async for one in news:
            if one is None:
                yield format_sse_event(comment="keep-alive")
            else:
                yield format_sse_event(event=one.event, data_str=one.data)
    except TwiggyError:
        # The response has begun, so an error cannot be sent. The browser connects again.
        log.warning("group_stream_broken", group_id=str(group_id), exc_info=True)


@router.get("/groups/{group_id}", dependencies=[Depends(group_stream)])
async def follow(group_id: UUID, caller: GroupCaller, groups: Groups) -> Response:
    if not await groups.is_running(group_id, caller):
        # Browsers reconnect whenever a stream ends. This status is how to tell them to stop.
        return Response(status_code=204)
    news = groups.follow(group_id, caller)
    # Listen before the response starts. A page that reads the group once it is connected then
    # misses nothing.
    await anext(news)
    return EventSourceResponse(
        _stream(news, group_id),
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )
