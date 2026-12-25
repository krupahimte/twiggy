"""Access tokens, which let a tool act for a user without a browser."""

import secrets
from hashlib import sha256
from uuid import UUID

from twiggy.domain.errors import TokenLabelTakenError, TokenNotFoundError
from twiggy.repositories.token_repo import TokenRepo
from twiggy_schemas.user import TokenCreatedResponse, TokenListResponse, TokenSummary

PREFIX = "twg_"


def _hash(raw: str) -> str:
    # The token is random, so a fast hash is enough, and it can be looked up.
    return sha256(raw.encode()).hexdigest()


class TokenService:
    def __init__(self, tokens: TokenRepo) -> None:
        self.tokens = tokens

    async def create(self, user_id: UUID, label: str) -> TokenCreatedResponse:
        """Create a token. The raw value is in this answer only, and is not kept anywhere."""
        raw = PREFIX + secrets.token_urlsafe(32)
        token = await self.tokens.add(user_id, label, _hash(raw))
        if token is None:
            raise TokenLabelTakenError
        return TokenCreatedResponse(id=token.id, label=token.label, token=raw)

    async def active(self, user_id: UUID) -> TokenListResponse:
        tokens = await self.tokens.active(user_id)
        return TokenListResponse(items=[TokenSummary.model_validate(token) for token in tokens])

    async def revoke(self, user_id: UUID, token_id: UUID) -> None:
        if not await self.tokens.revoke(user_id, token_id):
            raise TokenNotFoundError
