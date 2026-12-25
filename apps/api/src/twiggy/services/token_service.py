"""Access tokens, which let a tool act for a user without a browser."""

import secrets
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import UUID

from pydantic import SecretStr

from twiggy.domain.errors import (
    TokenInvalidError,
    TokenLabelTakenError,
    TokenNotFoundError,
    TokenRevokedError,
)
from twiggy.repositories.token_repo import TokenRepo
from twiggy_schemas.entities import Token
from twiggy_schemas.user import TokenCreatedResponse, TokenListResponse, TokenSummary

PREFIX = "twg_"
# Saves a database write on most requests. The time shown can be this much behind.
USED_EVERY = timedelta(minutes=1)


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

    async def authenticate(self, raw: SecretStr) -> Token:
        """Find the token a caller sent. Checked on every request, so revoking works at once."""
        value = raw.get_secret_value()
        token = await self.tokens.by_hash(_hash(value)) if value.startswith(PREFIX) else None
        if token is None:
            raise TokenInvalidError
        if token.revoked_at:
            raise TokenRevokedError
        return token

    async def record_use(self, token: Token) -> None:
        if token.last_used_at is None or datetime.now(UTC) - token.last_used_at >= USED_EVERY:
            await self.tokens.mark_used(token.token_hash)
