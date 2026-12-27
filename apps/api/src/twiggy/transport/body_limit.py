"""Stop reading a request that is far larger than any real one.

FastAPI reads the whole body into memory before it runs a route's checks. Without this, anyone
could fill the server's memory, without an account and without reaching a rate limit.
"""

from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

LARGEST = 1_000_000
# A whole chat with all its menus. The web app accepts no more than this itself.
LARGEST_CHAT = 5_000_000


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = LARGEST_CHAT if scope["path"].startswith("/internal/") else LARGEST
        read = 0

        async def receive_some() -> Message:
            nonlocal read
            message = await receive()
            read += len(message.get("body", b""))
            if read > limit:
                # Raised inside the route, so it becomes an answer like any other error.
                raise HTTPException(413)
            return message

        await self.app(scope, receive_some, send)
