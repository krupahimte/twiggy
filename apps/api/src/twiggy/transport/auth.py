"""Who is making this request."""

from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request
from pydantic import SecretStr

from twiggy.domain.errors import NotPermittedError, TokenMissingError
from twiggy.domain.rate_limit import Limit
from twiggy.services.auth_service import AuthService
from twiggy.services.rate_limit_service import API_PER_TOKEN, RateLimitService
from twiggy.services.token_service import TokenService
from twiggy.transport.cookies import keep_session, session_id_from
from twiggy.transport.csrf import bearer_token, has_bearer
from twiggy.transport.rate_limit import count


@dataclass(frozen=True)
class AuthenticatedUser:
    id: UUID


def auth_service(request: Request) -> AuthService:
    service: AuthService = request.app.state.auth_service
    return service


Auth = Annotated[AuthService, Depends(auth_service)]


async def _from_token(request: Request, raw: SecretStr, limit: Limit) -> AuthenticatedUser:
    tokens: TokenService = request.app.state.token_service
    limits: RateLimitService = request.app.state.rate_limits
    token = await tokens.authenticate(raw)
    await count(request, limits, limit, str(token.id))
    await tokens.record_use(token)
    return AuthenticatedUser(token.user_id)


async def _from_cookie(request: Request, auth: AuthService) -> AuthenticatedUser:
    session_id = session_id_from(request)
    if session_id is None:
        raise TokenMissingError
    user_id = await auth.authenticate(session_id)
    keep_session(request, session_id)
    return AuthenticatedUser(user_id)


async def authenticated_user(request: Request, auth: Auth) -> AuthenticatedUser:
    # The CSRF guard skips requests with a bearer token, so their cookies must not count.
    # An empty token is still one, so compare with None.
    if (raw := bearer_token(request)) is not None:
        return await _from_token(request, raw, API_PER_TOKEN)
    return await _from_cookie(request, auth)


async def token_user(request: Request, limit: Limit) -> AuthenticatedUser:
    """Accept an access token and nothing else, whatever cookies came with it."""
    raw = bearer_token(request)
    if raw is None:
        raise TokenMissingError
    return await _from_token(request, raw, limit)


async def cookie_user(request: Request, auth: Auth) -> AuthenticatedUser:
    if has_bearer(request):
        raise NotPermittedError
    return await _from_cookie(request, auth)


CurrentUser = Annotated[AuthenticatedUser, Depends(authenticated_user)]
# For what an access token must not do, such as creating more tokens.
CookieUser = Annotated[AuthenticatedUser, Depends(cookie_user)]
