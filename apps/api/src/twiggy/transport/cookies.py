"""The two web session cookies.

ASSUMES A PROXY. The browser only ever talks to the web app's domain, and the web app forwards
/api/v1/* and /events/* here. That is why these cookies have no Domain attribute, and why the
page can read `twg_csrf`. If the browser called this API on its own domain instead, the page
could not read that cookie, and every change would fail the CSRF check in production while
still working on localhost, where ports share cookies. The proxy must pass Cookie, Set-Cookie,
Origin and X-CSRF-Token through unchanged.

`twg_session` holds the raw session ID, and scripts cannot read it.
`twg_csrf` is an HMAC of that ID. The page reads it and repeats it in the X-CSRF-Token header.
"""

import hmac
from hashlib import sha256

from pydantic import SecretStr
from starlette.datastructures import MutableHeaders
from starlette.requests import HTTPConnection
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from twiggy.domain.session import SESSION_TTL

SESSION_COOKIE = "twg_session"
CSRF_COOKIE = "twg_csrf"


def csrf_token(session_id: SecretStr, secret: SecretStr) -> str:
    # The prefix keeps this apart from anything else signed with the same secret.
    message = f"csrf:{session_id.get_secret_value()}".encode()
    return hmac.new(secret.get_secret_value().encode(), message, sha256).hexdigest()


def session_id_from(request: HTTPConnection) -> SecretStr | None:
    raw = request.cookies.get(SESSION_COOKIE)
    return SecretStr(raw) if raw else None


def keep_session(request: HTTPConnection, session_id: SecretStr) -> None:
    """Send both cookies with the response, which restarts their seven days."""
    request.state.session_cookie = session_id


def end_session(request: HTTPConnection) -> None:
    """Remove both cookies from the browser."""
    request.state.session_cookie = None


class CookieMiddleware:
    """Applies `keep_session` and `end_session` to whatever response is sent, errors included."""

    def __init__(self, app: ASGIApp, secret: SecretStr, secure: bool) -> None:
        self.app = app
        self.secret = secret
        self.secure = secure

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        state = scope.setdefault("state", {})

        async def send_with_cookies(message: Message) -> None:
            if message["type"] == "http.response.start" and "session_cookie" in state:
                headers = MutableHeaders(scope=message)
                for cookie in self._cookies(state["session_cookie"]):
                    headers.append("set-cookie", cookie)
            await send(message)

        await self.app(scope, receive, send_with_cookies)

    def _cookies(self, session_id: SecretStr | None) -> list[str]:
        jar = Response()
        values = {SESSION_COOKIE: "", CSRF_COOKIE: ""}
        if session_id:
            values = {
                SESSION_COOKIE: session_id.get_secret_value(),
                CSRF_COOKIE: csrf_token(session_id, self.secret),
            }
        for name, value in values.items():
            jar.set_cookie(
                name,
                value,
                max_age=int(SESSION_TTL.total_seconds()) if session_id else 0,
                path="/",
                secure=self.secure,
                httponly=name == SESSION_COOKIE,
                samesite="lax",
            )
        return jar.headers.getlist("set-cookie")
