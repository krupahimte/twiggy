"""Refuse changes that another website made the browser send.

ASSUMES A PROXY. The browser only ever talks to the web app's domain, and the web app forwards
/api/v1/* and /events/* here. The page can therefore read the `twg_csrf` cookie and repeat it in
X-CSRF-Token. The proxy must pass Origin, Cookie and X-CSRF-Token through unchanged: without
them every change is refused. The allowed origins are the web app's, not this API's.

- Signup and login have no session to protect yet, so they need an Origin on the allowed list.
- A bearer token skips the check, because browsers never attach one by themselves. Whatever
  authenticates such a request must then ignore its cookies.
- A guest in a group has no session either. Their cookie is not sent along by other websites, and
  to be sure, the Origin counts here too.
- Any other change made with the session cookie needs the token in both the cookie and header.
"""

import hmac
import re

from pydantic import SecretStr
from starlette.requests import Request

from twiggy.domain.errors import CsrfMismatchError
from twiggy.transport.cookies import CSRF_COOKIE, SESSION_COOKIE, csrf_token

HEADER = "X-CSRF-Token"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
GUEST_PATHS = "/api/v1/groups/"
SIGN_IN_PATHS = {"/api/v1/auth/signup", "/api/v1/auth/login"}


def bearer_token(request: Request) -> SecretStr | None:
    # The server trims "Bearer " to "Bearer". That is an empty token, not a missing one.
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer":
        return None
    return SecretStr(token.strip())


def has_bearer(request: Request) -> bool:
    return bearer_token(request) is not None


class CsrfGuard:
    """A dependency for the whole API router, so a new route cannot forget it."""

    def __init__(
        self, secret: SecretStr, origins: tuple[str, ...], preview_suffix: str | None = None
    ) -> None:
        self.secret = secret
        self.origins = origins
        # One label before the suffix, so nothing else can be slipped in front of it.
        self.preview = (
            re.compile(rf"https://[a-z0-9-]+{re.escape(preview_suffix)}")
            if preview_suffix
            else None
        )

    async def __call__(self, request: Request) -> None:
        if request.method in SAFE_METHODS:
            return
        if request.scope["path"] in SIGN_IN_PATHS:
            allowed = self._allowed(request.headers.get("Origin", ""))
        elif has_bearer(request):
            return
        elif SESSION_COOKIE not in request.cookies:
            if not request.scope["path"].startswith(GUEST_PATHS):
                return
            allowed = self._allowed(request.headers.get("Origin", ""))
        else:
            allowed = self._token_matches(request)
        if not allowed:
            raise CsrfMismatchError

    def _allowed(self, origin: str) -> bool:
        # A missing header is refused too, or a proxy that drops it would turn the check off.
        return origin in self.origins or bool(self.preview and self.preview.fullmatch(origin))

    def _token_matches(self, request: Request) -> bool:
        expected = csrf_token(SecretStr(request.cookies[SESSION_COOKIE]), self.secret).encode()
        given = (request.headers.get(HEADER, ""), request.cookies.get(CSRF_COOKIE, ""))
        return all(hmac.compare_digest(value.encode(), expected) for value in given)
