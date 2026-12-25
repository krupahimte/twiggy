"""Throwaway users, for our own automated tests only."""

import hmac

from fastapi import APIRouter, Request
from pydantic import SecretStr

from twiggy.domain.errors import EvalSecretError
from twiggy.services.eval_service import EvalService
from twiggy_schemas.user import EvalTokenRequest, EvalTokenResponse

router = APIRouter(prefix="/eval")


class EvalGuard:
    """A dependency that lets in only callers who know the secret."""

    def __init__(self, secret: SecretStr) -> None:
        self.secret = secret.get_secret_value().encode()

    async def __call__(self, request: Request) -> None:
        given = request.headers.get("X-Eval-Secret", "").encode()
        if not hmac.compare_digest(given, self.secret):
            raise EvalSecretError


@router.post("/tokens", status_code=201)
async def create(request: Request, body: EvalTokenRequest) -> EvalTokenResponse:
    service: EvalService = request.app.state.eval_service
    return await service.create(body)
