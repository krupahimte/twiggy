"""Who is making this request."""

from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request

from twiggy.domain.errors import NotPermittedError, TokenInvalidError, TokenMissingError
from twiggy.services.auth_service import AuthService
from twiggy.transport.cookies import keep_session, session_id_from
from twiggy.transport.csrf import has_bearer


@dataclass(frozen=True)
class AuthenticatedUser:
    id: UUID


def auth_service(request: Request) -> AuthService:
    service: AuthService = request.app.state.auth_service
    return service


Auth = Annotated[AuthService, Depends(auth_service)]


async def _from_cookie(request: Request, auth: AuthService) -> AuthenticatedUser:
    session_id = session_id_from(request)
    if session_id is None:
        raise TokenMissingError
    user_id = await auth.authenticate(session_id)
    keep_session(request, session_id)
    return AuthenticatedUser(user_id)


async def authenticated_user(request: Request, auth: Auth) -> AuthenticatedUser:
    # The CSRF guard skips requests with a bearer token, so their cookies must not count.
    if has_bearer(request):
        raise TokenInvalidError
    return await _from_cookie(request, auth)


async def cookie_user(request: Request, auth: Auth) -> AuthenticatedUser:
    if has_bearer(request):
        raise NotPermittedError
    return await _from_cookie(request, auth)


CurrentUser = Annotated[AuthenticatedUser, Depends(authenticated_user)]
# For what an access token must not do, such as creating more tokens.
CookieUser = Annotated[AuthenticatedUser, Depends(cookie_user)]
