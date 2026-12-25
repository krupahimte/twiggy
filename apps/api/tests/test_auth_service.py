"""Signup and login, over a real login as the limited role."""

import asyncio
import threading
from collections.abc import Awaitable, Callable
from uuid import UUID

import pytest
from argon2 import PasswordHasher
from pydantic import SecretStr
from sqlalchemy import func, select, update

from tests.helpers import REDIS_URL, Factory, as_app, open_redis
from twiggy.db.models import User
from twiggy.domain.errors import (
    EmailTakenError,
    InvalidCredentialsError,
    RedisUnavailableError,
    SessionExpiredError,
    WeakPasswordError,
)
from twiggy.repositories.session_repo import SessionRepo
from twiggy.repositories.user_repo import UserRepo
from twiggy.services import auth_service
from twiggy.services.auth_service import AuthService, SignIn
from twiggy_schemas.user import UserSummary

pytestmark = pytest.mark.usefixtures("app_login")

PASSWORD = SecretStr("Mango-lassi-42")


def run[T](work: Callable[[AuthService, Factory], Awaitable[T]], redis_url: str = REDIS_URL) -> T:
    async def go(factory: Factory) -> T:
        async with open_redis(redis_url) as redis:
            return await work(AuthService(UserRepo(factory), SessionRepo(redis)), factory)

    return as_app(go)


async def stored(factory: Factory, email: str) -> list[str]:
    async with factory() as session:
        return list(await session.scalars(select(User.password_hash).where(User.email == email)))


def test_signup_stores_an_argon2id_hash_and_returns_no_secret() -> None:
    async def work(auth: AuthService, factory: Factory) -> tuple[UserSummary, list[str]]:
        user = await auth.signup("hash@x.in", PASSWORD)
        return user.user, await stored(factory, "hash@x.in")

    user, hashes = run(work)
    assert user.email == "hash@x.in"
    assert "password_hash" not in UserSummary.model_fields
    assert len(hashes) == 1
    # At least 19 MiB of memory and two passes, the usual minimum for this algorithm.
    kind, _, params = hashes[0].split("$")[1:4]
    cost = dict(p.split("=") for p in params.split(","))
    assert kind == "argon2id"
    assert int(cost["m"]) >= 19 * 1024
    assert int(cost["t"]) >= 2
    assert PASSWORD.get_secret_value() not in hashes[0]


def test_same_password_gives_different_hashes() -> None:
    async def work(auth: AuthService, factory: Factory) -> list[str]:
        await auth.signup("salt1@x.in", PASSWORD)
        await auth.signup("salt2@x.in", PASSWORD)
        return await stored(factory, "salt1@x.in") + await stored(factory, "salt2@x.in")

    first, second = run(work)
    assert first != second


def test_only_one_of_several_simultaneous_signups_wins() -> None:
    async def work(auth: AuthService, factory: Factory) -> tuple[list[object], int | None]:
        emails = ("race@x.in", "RACE@x.in", "race@x.in", "Race@X.in")
        results = await asyncio.gather(
            *(auth.signup(e, PASSWORD) for e in emails), return_exceptions=True
        )
        async with factory() as session:
            count = select(func.count()).select_from(User).where(User.email == "race@x.in")
            return list(results), await session.scalar(count)

    results, count = run(work)
    assert sum(isinstance(r, SignIn) for r in results) == 1
    assert sum(isinstance(r, EmailTakenError) for r in results) == 3
    assert count == 1


def test_common_password_creates_no_account() -> None:
    async def work(auth: AuthService, factory: Factory) -> list[str]:
        with pytest.raises(WeakPasswordError) as caught:
            await auth.signup("weak@x.in", SecretStr("Password1234!"))
        assert "password1234" not in repr(caught.value).lower()
        return await stored(factory, "weak@x.in")

    assert run(work) == []


def test_email_of_a_deleted_account_can_be_used_again() -> None:
    async def work(auth: AuthService, factory: Factory) -> tuple[UserSummary, UserSummary]:
        old = (await auth.signup("again@x.in", PASSWORD)).user
        async with factory.begin() as session:
            await session.execute(
                update(User).where(User.id == old.id).values(deleted_at=func.now())
            )
        return old, (await auth.signup("again@x.in", PASSWORD)).user

    old, new = run(work)
    assert old.id != new.id


def test_hashing_runs_outside_the_event_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    threads: list[str] = []

    class Spy(PasswordHasher):
        def hash(self, password: str | bytes, *, salt: bytes | None = None) -> str:
            threads.append(threading.current_thread().name)
            return super().hash(password, salt=salt)

    monkeypatch.setattr(auth_service, "HASHER", Spy())

    async def work(auth: AuthService, factory: Factory) -> None:
        await auth.signup("thread@x.in", PASSWORD)

    run(work)
    assert [name.startswith("argon2") for name in threads] == [True]


def test_login_returns_the_account_whatever_the_case_of_the_email() -> None:
    async def work(auth: AuthService, factory: Factory) -> tuple[UserSummary, UserSummary]:
        created = await auth.signup("login@x.in", PASSWORD)
        return created.user, (await auth.login("LOGIN@x.in", PASSWORD)).user

    created, found = run(work)
    assert found == created


@pytest.mark.parametrize("case", ["wrong password", "unknown email", "deleted account"])
def test_failed_logins_look_the_same_and_do_the_same_work(
    monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    checked: list[str] = []
    real = auth_service._matches

    def spy(password_hash: str, password: str) -> bool:
        checked.append(password_hash.rsplit("$", 2)[0])
        return real(password_hash, password)

    monkeypatch.setattr(auth_service, "_matches", spy)
    email = f"{case.replace(' ', '-')}@x.in"

    async def work(auth: AuthService, factory: Factory) -> InvalidCredentialsError:
        password = PASSWORD
        if case != "unknown email":
            await auth.signup(email, PASSWORD)
        if case == "wrong password":
            password = SecretStr("Mango-lassi-43")
        if case == "deleted account":
            async with factory.begin() as session:
                await session.execute(
                    update(User).where(User.email == email).values(deleted_at=func.now())
                )
        with pytest.raises(InvalidCredentialsError) as caught:
            await auth.login(email, password)
        return caught.value

    error = run(work)
    assert str(error) == "Email or password is incorrect."
    assert error.details == {}
    # One check each time, at the same cost.
    assert checked == [auth_service.DUMMY_HASH.rsplit("$", 2)[0]]


def test_dummy_password_never_opens_an_account() -> None:
    async def work(auth: AuthService, factory: Factory) -> None:
        with pytest.raises(InvalidCredentialsError):
            await auth.login("nobody@x.in", SecretStr(auth_service.DUMMY_HASH))

    run(work)


def test_signup_and_login_open_separate_sessions_for_the_user() -> None:
    async def work(auth: AuthService, factory: Factory) -> tuple[SignIn, SignIn, UUID, UUID]:
        first = await auth.signup("two@x.in", PASSWORD)
        second = await auth.login("two@x.in", PASSWORD)
        return (
            first,
            second,
            await auth.authenticate(first.session_id),
            await auth.authenticate(second.session_id),
        )

    first, second, one, two = run(work)
    assert first.session_id != second.session_id
    assert one == two == first.user.id
    assert first.session_id.get_secret_value() not in repr(first)


def test_logout_ends_only_that_session() -> None:
    async def work(auth: AuthService, factory: Factory) -> tuple[UUID, UUID]:
        here = await auth.signup("out@x.in", PASSWORD)
        other = await auth.login("out@x.in", PASSWORD)
        await auth.logout(here.session_id)
        with pytest.raises(SessionExpiredError):
            await auth.authenticate(here.session_id)
        await auth.logout(here.session_id)
        return here.user.id, await auth.authenticate(other.session_id)

    expected, still_in = run(work)
    assert still_in == expected


def test_signup_without_redis_keeps_an_account_that_can_log_in_later() -> None:
    async def broken(auth: AuthService, factory: Factory) -> None:
        with pytest.raises(RedisUnavailableError):
            await auth.signup("later@x.in", PASSWORD)

    async def fixed(auth: AuthService, factory: Factory) -> SignIn:
        return await auth.login("later@x.in", PASSWORD)

    # Nothing listens on port 1.
    run(broken, "redis://127.0.0.1:1/0")
    assert run(fixed).user.email == "later@x.in"
