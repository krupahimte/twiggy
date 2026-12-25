"""Throwaway users for automated tests of assistants."""

import secrets
from uuid import uuid4

from pydantic import SecretStr

from twiggy.domain.errors import EmailTakenError
from twiggy.repositories.profile_repo import ProfileRepo
from twiggy.repositories.user_repo import UserRepo
from twiggy.services.auth_service import hash_password
from twiggy.services.token_service import TokenService
from twiggy_schemas.user import EvalTokenRequest, EvalTokenResponse

# An order needs an address. Nobody lives here.
ADDRESS = "1 Test Street"


class EvalService:
    def __init__(self, users: UserRepo, profiles: ProfileRepo, tokens: TokenService) -> None:
        self.users = users
        self.profiles = profiles
        self.tokens = tokens

    async def create(self, wishes: EvalTokenRequest) -> EvalTokenResponse:
        """Create a user who is ready to order, and a token to act for them."""
        # Nobody learns the password, and mail to .invalid never arrives anywhere.
        password = await hash_password(SecretStr(secrets.token_urlsafe(32)))
        user = await self.users.add(f"eval-{uuid4().hex}@eval.invalid", password)
        if user is None:
            raise EmailTakenError
        profile = wishes.model_dump(mode="json", exclude={"budget_paise"})
        profile |= {"default_budget_paise": wishes.budget_paise, "address": ADDRESS}
        await self.profiles.save(user.id, profile)
        token = await self.tokens.create(user.id, "eval")
        return EvalTokenResponse(token=token.token, user_id=user.id)
