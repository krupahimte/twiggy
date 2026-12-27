"""Managing access tokens.

Only with the session cookie: a stolen token could otherwise create more tokens, and keep working
after it is revoked.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from twiggy.services.rate_limit_service import TOKENS_PER_USER
from twiggy.services.token_service import TokenService
from twiggy.transport.auth import CookieUser
from twiggy.transport.rate_limit import count
from twiggy_schemas.user import TokenCreatedResponse, TokenCreateRequest, TokenListResponse

router = APIRouter(prefix="/tokens")


def token_service(request: Request) -> TokenService:
    service: TokenService = request.app.state.token_service
    return service


Tokens = Annotated[TokenService, Depends(token_service)]


@router.get("")
async def active(user: CookieUser, tokens: Tokens) -> TokenListResponse:
    return await tokens.active(user.id)


@router.post("", status_code=201)
async def create(
    request: Request, body: TokenCreateRequest, user: CookieUser, tokens: Tokens
) -> TokenCreatedResponse:
    await count(request, request.app.state.rate_limits, TOKENS_PER_USER, str(user.id))
    return await tokens.create(user.id, body.label)


@router.delete("/{token_id}", status_code=204)
async def revoke(token_id: UUID, user: CookieUser, tokens: Tokens) -> None:
    await tokens.revoke(user.id, token_id)
