"""Accounts, passwords and web sessions."""

import asyncio
import secrets
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from pydantic import SecretStr

from twiggy.domain.errors import (
    EmailTakenError,
    InvalidCredentialsError,
    SessionExpiredError,
    WeakPasswordError,
)
from twiggy.repositories.session_repo import SessionRepo
from twiggy.repositories.user_repo import UserRepo
from twiggy.services.common_passwords import is_common
from twiggy_schemas.entities import User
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


async def hash_password(password: SecretStr) -> str:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(POOL, HASHER.hash, password.get_secret_value())


async def _verify(password_hash: str, password: SecretStr) -> bool:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(POOL, _matches, password_hash, password.get_secret_value())


@dataclass(frozen=True)
class SignIn:
    user: UserSummary
    session_id: SecretStr


class AuthService:
    def __init__(self, users: UserRepo, sessions: SessionRepo) -> None:
        self.users = users
        self.sessions = sessions

    async def signup(
        self, email: str, password: SecretStr, replaces: SecretStr | None = None
    ) -> SignIn:
        """Create an account and sign in, ending the session this browser had before.

        Length and character rules are checked by the request model. If Redis is down, the
        account exists but nobody is signed in, and logging in later works.
        """
        if is_common(password.get_secret_value()):
            raise WeakPasswordError
        user = await self.users.add(email, await hash_password(password))
        if user is None:
            raise EmailTakenError
        return await self._open(user, replaces)

    async def login(
        self, email: str, password: SecretStr, replaces: SecretStr | None = None
    ) -> SignIn:
        """Sign in, ending the session this browser had before."""
        user = await self.users.by_email(email)
        matches = await _verify(user.password_hash if user else DUMMY_HASH, password)
        if user is None or not matches:
            raise InvalidCredentialsError
        return await self._open(user, replaces)

    async def authenticate(self, session_id: SecretStr) -> UUID:
        """Return whose session this is, and keep it alive."""
        session = await self.sessions.get(session_id)
        if session is None:
            raise SessionExpiredError
        return session.user_id

    async def logout(self, session_id: SecretStr) -> None:
        """End this session only. Other browsers stay signed in."""
        await self.sessions.delete(session_id)

    async def _open(self, user: User, replaces: SecretStr | None) -> SignIn:
        # Always a new ID, so one planted in the browser beforehand is never signed in.
        session_id = await self.sessions.create(user.id)
        if replaces:
            await self.sessions.delete(replaces)
        return SignIn(user=UserSummary.model_validate(user), session_id=session_id)
