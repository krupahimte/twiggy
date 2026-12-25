"""Give every request an ID, and put it on the response and on each log line."""

import re
import time

import structlog
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from twiggy.db.models import uuid7

HEADER = "X-Request-ID"
# Client IDs end up in logs, so anything unusual is replaced.
SAFE = re.compile(r"[A-Za-z0-9_-]{1,128}")

log = structlog.stdlib.get_logger(__name__)


class RequestIdMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        given = Headers(scope=scope).get(HEADER, "")
        request_id = given if SAFE.fullmatch(given) else str(uuid7())
        status = 500
        start = time.perf_counter()

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)[HEADER] = request_id
            await send(message)

        with structlog.contextvars.bound_contextvars(request_id=request_id):
            try:
                await self.app(scope, receive, send_with_id)
            except Exception:
                log.exception("request_failed")
                raise
            finally:
                log.info(
                    "request",
                    method=scope["method"],
                    # The pattern, not the real path, which can contain a share token.
                    route=getattr(scope.get("route"), "path", None),
                    status=status,
                    duration_ms=round((time.perf_counter() - start) * 1000, 1),
                )
