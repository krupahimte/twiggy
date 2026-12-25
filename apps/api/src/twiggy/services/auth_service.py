"""Accounts and passwords."""

import asyncio
import secrets
from concurrent.futures import ThreadPoolExecutor

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from pydantic import SecretStr

from twiggy.domain.errors import EmailTakenError, InvalidCredentialsError, WeakPasswordError
from twiggy.repositories.user_repo import UserRepo
from twiggy.services.common_passwords import is_common
from twiggy_schemas.user import UserSummary

# Argon2id with the library's defaults, written into each hash so they can change later.
HASHER = PasswordHasher()
# Each hash takes 64 MiB, so a burst of logins has to queue instead of using up the memory.
POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="argon2")
# Checked when the email is unknown, so that answer takes as long as a wrong password.
DUMMY_HASH = HASHER.hash(secrets.token_urlsafe())


def _matches(password_hash: str, password: str) -> bool:
    try:
        return HASHER.verify(password_hash, password)
    except VerifyMismatchError:
        return False


async def _hash(password: SecretStr) -> str:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(POOL, HASHER.hash, password.get_secret_value())


async def _verify(password_hash: str, password: SecretStr) -> bool:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(POOL, _matches, password_hash, password.get_secret_value())


class AuthService:
    def __init__(self, users: UserRepo) -> None:
        self.users = users

    async def signup(self, email: str, password: SecretStr) -> UserSummary:
        """Create an account. Length and character rules are checked by the request model."""
        if is_common(password.get_secret_value()):
            raise WeakPasswordError
        user = await self.users.add(email, await _hash(password))
        if user is None:
            raise EmailTakenError
        return UserSummary.model_validate(user)

    async def login(self, email: str, password: SecretStr) -> UserSummary:
        user = await self.users.by_email(email)
        matches = await _verify(user.password_hash if user else DUMMY_HASH, password)
        if user is None or not matches:
            raise InvalidCredentialsError
        return UserSummary.model_validate(user)
