"""Give every request an ID, and put it on the response, each log line and the trace."""

import re
import time

import structlog
from opentelemetry import trace
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from twiggy.domain.ids import uuid7
from twiggy.telemetry import metrics

HEADER = "X-Request-ID"
# Client IDs end up in logs, so anything unusual is replaced.
SAFE = re.compile(r"[A-Za-z0-9_-]{1,128}")
# A caller may send any word as the method, and metrics must not store them all.
METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}

log = structlog.stdlib.get_logger(__name__)


class RequestIdMiddleware:
    def __init__(self, app: ASGIApp, tracer: trace.Tracer | None = None) -> None:
        self.app = app
        self.tracer = tracer or trace.get_tracer(__name__)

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

        method = scope["method"]
        with (
            structlog.contextvars.bound_contextvars(request_id=request_id),
            self.tracer.start_as_current_span(
                method,
                kind=trace.SpanKind.SERVER,
                attributes={"http.request.method": method, "twiggy.request_id": request_id},
                # Exception text can hold user data, and spans leave this server. The log has it.
                record_exception=False,
                set_status_on_exception=False,
            ) as span,
        ):
            try:
                await self.app(scope, receive, send_with_id)
            except Exception as exc:
                span.set_attribute("error.type", type(exc).__qualname__)
                log.exception("request_failed")
                raise
            finally:
                # The pattern, not the real path, which can contain a share token.
                route = getattr(scope.get("route"), "path", None)
                if route:
                    span.update_name(f"{method} {route}")
                    span.set_attribute("http.route", route)
                span.set_attribute("http.response.status_code", status)
                if status >= 500:
                    span.set_status(trace.StatusCode.ERROR)
                seconds = time.perf_counter() - start
                if not scope["path"].startswith("/events/"):
                    metrics.requests.record(
                        seconds,
                        {
                            "method": method if method in METHODS else "other",
                            "route": route or "",
                            "status": status,
                        },
                    )
                log.info(
                    "request",
                    method=method,
                    route=route,
                    status=status,
                    duration_ms=round(seconds * 1000, 1),
                )
