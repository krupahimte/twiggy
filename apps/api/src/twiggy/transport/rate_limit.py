"""Refuse callers who are over a rate limit, and tell everyone where they stand.

Visitors arrive through the web app's proxy, so the connection itself always comes from there.
The proxy must send the visitor's address in X-Real-IP, and prove who it is with X-Proxy-Secret.
Anyone else can reach this API directly and put what they like in X-Real-IP, so without the
secret the header is ignored and the address of the connection counts.
"""

import hmac
from ipaddress import IPv6Address, ip_address

import structlog
from pydantic import SecretStr
from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from twiggy.domain.errors import RateLimitError
from twiggy.domain.rate_limit import Limit, Usage
from twiggy.services.rate_limit_service import RateLimitService

log = structlog.stdlib.get_logger(__name__)


def _group(address: str) -> str | None:
    """Return the address to count under, or None if this is not an IP address."""
    try:
        ip = ip_address(address.strip())
    except ValueError:
        return None
    if not isinstance(ip, IPv6Address):
        return str(ip)
    if ip.ipv4_mapped:
        return str(ip.ipv4_mapped)
    # One connection usually owns a whole /64, and could use a new address for every request.
    return f"{IPv6Address(int(ip) >> 64 << 64)}/64"


def caller_address(request: Request, proxy_secret: SecretStr | None) -> str:
    given = request.headers.get("X-Proxy-Secret", "").encode()
    if proxy_secret and hmac.compare_digest(given, proxy_secret.get_secret_value().encode()):
        if address := _group(request.headers.get("X-Real-IP", "")):
            return address
        log.warning("proxy_sent_no_visitor_address")
    return (_group(request.client.host) if request.client else None) or "unknown"


async def count(request: Request, service: RateLimitService, limit: Limit, subject: str) -> None:
    """Count this request, and refuse it if the limit is used up."""
    usage = await service.use(limit, subject)
    request.state.rate_limit = usage
    if not usage.allowed:
        raise RateLimitError


class LimitByAddress:
    """A dependency that counts each request under the caller's IP address."""

    def __init__(
        self, service: RateLimitService, limit: Limit, proxy_secret: SecretStr | None
    ) -> None:
        self.service = service
        self.limit = limit
        self.proxy_secret = proxy_secret

    async def __call__(self, request: Request) -> None:
        address = caller_address(request, self.proxy_secret)
        await count(request, self.service, self.limit, address)


class RateLimitHeadersMiddleware:
    """Adds the headers to whatever response is sent, errors included."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        state = scope.setdefault("state", {})

        async def send_with_headers(message: Message) -> None:
            usage: Usage | None = state.get("rate_limit")
            if message["type"] == "http.response.start" and usage:
                headers = MutableHeaders(scope=message)
                headers["X-RateLimit-Limit"] = str(usage.limit)
                headers["X-RateLimit-Remaining"] = str(usage.remaining)
                headers["X-RateLimit-Reset"] = str(usage.reset_at)
                if not usage.allowed:
                    headers["Retry-After"] = str(usage.retry_after)
            await send(message)

        await self.app(scope, receive, send_with_headers)
