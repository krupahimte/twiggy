"""Signup and login, over a real login as the limited role."""

import asyncio
import threading

import pytest
from argon2 import PasswordHasher
from pydantic import SecretStr
from sqlalchemy import func, select, update

from tests.helpers import Factory, as_app
from twiggy.db.models import User
from twiggy.domain.errors import EmailTakenError, InvalidCredentialsError, WeakPasswordError
from twiggy.repositories.user_repo import UserRepo
from twiggy.services import auth_service
from twiggy.services.auth_service import AuthService
from twiggy_schemas.user import UserSummary

pytestmark = pytest.mark.usefixtures("app_login")

PASSWORD = SecretStr("Mango-lassi-42")


def service(factory: Factory) -> AuthService:
    return AuthService(UserRepo(factory))


async def stored(factory: Factory, email: str) -> list[str]:
    async with factory() as session:
        return list(await session.scalars(select(User.password_hash).where(User.email == email)))


def test_signup_stores_an_argon2id_hash_and_returns_no_secret() -> None:
    async def work(factory: Factory) -> tuple[UserSummary, list[str]]:
        user = await service(factory).signup("hash@x.in", PASSWORD)
        return user, await stored(factory, "hash@x.in")

    user, hashes = as_app(work)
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
    async def work(factory: Factory) -> list[str]:
        await service(factory).signup("salt1@x.in", PASSWORD)
        await service(factory).signup("salt2@x.in", PASSWORD)
        return await stored(factory, "salt1@x.in") + await stored(factory, "salt2@x.in")

    first, second = as_app(work)
    assert first != second


def test_only_one_of_several_simultaneous_signups_wins() -> None:
    async def work(factory: Factory) -> tuple[list[object], int | None]:
        emails = ("race@x.in", "RACE@x.in", "race@x.in", "Race@X.in")
        results = await asyncio.gather(
            *(service(factory).signup(e, PASSWORD) for e in emails), return_exceptions=True
        )
        async with factory() as session:
            count = select(func.count()).select_from(User).where(User.email == "race@x.in")
            return list(results), await session.scalar(count)

    results, count = as_app(work)
    assert sum(isinstance(r, UserSummary) for r in results) == 1
    assert sum(isinstance(r, EmailTakenError) for r in results) == 3
    assert count == 1


def test_common_password_creates_no_account() -> None:
    async def work(factory: Factory) -> list[str]:
        with pytest.raises(WeakPasswordError) as caught:
            await service(factory).signup("weak@x.in", SecretStr("Password1234!"))
        assert "password1234" not in repr(caught.value).lower()
        return await stored(factory, "weak@x.in")

    assert as_app(work) == []


def test_email_of_a_deleted_account_can_be_used_again() -> None:
    async def work(factory: Factory) -> tuple[UserSummary, UserSummary]:
        old = await service(factory).signup("again@x.in", PASSWORD)
        async with factory.begin() as session:
            await session.execute(
                update(User).where(User.id == old.id).values(deleted_at=func.now())
            )
        return old, await service(factory).signup("again@x.in", PASSWORD)

    old, new = as_app(work)
    assert old.id != new.id


def test_hashing_runs_outside_the_event_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    threads: list[str] = []

    class Spy(PasswordHasher):
        def hash(self, password: str | bytes, *, salt: bytes | None = None) -> str:
            threads.append(threading.current_thread().name)
            return super().hash(password, salt=salt)

    monkeypatch.setattr(auth_service, "HASHER", Spy())

    async def work(factory: Factory) -> None:
        await service(factory).signup("thread@x.in", PASSWORD)

    as_app(work)
    assert [name.startswith("argon2") for name in threads] == [True]


def test_login_returns_the_account_whatever_the_case_of_the_email() -> None:
    async def work(factory: Factory) -> tuple[UserSummary, UserSummary]:
        created = await service(factory).signup("login@x.in", PASSWORD)
        return created, await service(factory).login("LOGIN@x.in", PASSWORD)

    created, found = as_app(work)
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

    async def work(factory: Factory) -> InvalidCredentialsError:
        password = PASSWORD
        if case != "unknown email":
            await service(factory).signup(email, PASSWORD)
        if case == "wrong password":
            password = SecretStr("Mango-lassi-43")
        if case == "deleted account":
            async with factory.begin() as session:
                await session.execute(
                    update(User).where(User.email == email).values(deleted_at=func.now())
                )
        with pytest.raises(InvalidCredentialsError) as caught:
            await service(factory).login(email, password)
        return caught.value

    error = as_app(work)
    assert str(error) == "Email or password is incorrect."
    assert error.details == {}
    # One check each time, at the same cost.
    assert checked == [auth_service.DUMMY_HASH.rsplit("$", 2)[0]]


def test_dummy_password_never_opens_an_account() -> None:
    async def work(factory: Factory) -> None:
        with pytest.raises(InvalidCredentialsError):
            await service(factory).login("nobody@x.in", SecretStr(auth_service.DUMMY_HASH))

    as_app(work)
