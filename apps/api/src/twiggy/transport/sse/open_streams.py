"""How many live streams one person may keep open.

Each holds a connection to Redis for up to half an hour. Counted on this server only, because
that is what they would use up.
"""

from collections import Counter
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from fastapi import Request

from twiggy.domain.errors import RateLimitError
from twiggy.transport.auth import CurrentUser
from twiggy.transport.guest import GroupCaller

# One for each open tab.
MOST = 10


class OpenStreams:
    def __init__(self) -> None:
        self.open: Counter[UUID | None] = Counter()

    @asynccontextmanager
    async def one_more(self, who: UUID | None) -> AsyncIterator[None]:
        if self.open[who] >= MOST:
            raise RateLimitError
        self.open[who] += 1
        try:
            yield
        finally:
            self.open[who] -= 1
            if not self.open[who]:
                del self.open[who]


# FastAPI ends these only when the whole stream was sent, or the browser left.
async def user_stream(request: Request, user: CurrentUser) -> AsyncIterator[None]:
    streams: OpenStreams = request.app.state.open_streams
    async with streams.one_more(user.id):
        yield


async def group_stream(request: Request, caller: GroupCaller) -> AsyncIterator[None]:
    streams: OpenStreams = request.app.state.open_streams
    async with streams.one_more(caller.user_id or caller.participant_id):
        yield
