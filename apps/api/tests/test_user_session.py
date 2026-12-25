"""The per-request session, over a real login as the limited role."""

import asyncio
from collections.abc import Awaitable, Callable
from uuid import UUID

import pytest
from sqlalchemy import make_url, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from twiggy.config import database_url
from twiggy.db.models import Profile, User, uuid7
from twiggy.db.session import (
    create_engine,
    create_owner_engine,
    create_session_factory,
    user_session,
)

Factory = async_sessionmaker[AsyncSession]


@pytest.fixture
def app_login(migrated: None, monkeypatch: pytest.MonkeyPatch) -> None:
    async def allow() -> None:
        engine = create_owner_engine()
        async with engine.begin() as conn:
            await conn.exec_driver_sql("ALTER ROLE app LOGIN")
        await engine.dispose()

    asyncio.run(allow())
    url = make_url(database_url()).set(username="app")
    monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))


def run[T](work: Callable[[Factory], Awaitable[T]]) -> T:
    async def go() -> T:
        engine = create_engine()
        try:
            return await work(create_session_factory(engine))
        finally:
            await engine.dispose()

    return asyncio.run(go())


async def add_user(factory: Factory, city: str) -> UUID:
    """Create a user with a profile, using only what the limited role may do."""
    user = User(email=f"{uuid7()}@x.in", password_hash="h")
    async with factory.begin() as session:
        session.add(user)
    async with user_session(factory, user.id) as session:
        session.add(Profile(user_id=user.id, city=city))
    return user.id


@pytest.mark.usefixtures("app_login")
def test_a_user_cannot_read_or_change_the_profile_of_another() -> None:
    async def work(factory: Factory) -> tuple[list[str], int, str | None]:
        alice = await add_user(factory, "pune")
        bob = await add_user(factory, "delhi")
        async with user_session(factory, alice) as session:
            role = await session.scalar(text("SELECT current_user"))
            seen = list(await session.scalars(select(Profile.city)))
            changed = await session.scalars(
                update(Profile)
                .where(Profile.user_id == bob)
                .values(city="x")
                .returning(Profile.city)
            )
            return seen, len(changed.all()), role

    assert run(work) == (["pune"], 0, "app")


@pytest.mark.usefixtures("app_login")
def test_the_user_does_not_leak_into_the_next_transaction() -> None:
    pid = text("SELECT pg_backend_pid()")

    async def work(factory: Factory) -> tuple[bool, int, int]:
        alice = await add_user(factory, "pune")
        async with user_session(factory, alice) as session:
            first = await session.scalar(pid)
            before = len((await session.scalars(select(Profile))).all())
        async with factory.begin() as session:
            same = await session.scalar(pid) == first
            return same, before, len((await session.scalars(select(Profile))).all())

    # The same connection both times, or this would prove nothing.
    assert run(work) == (True, 1, 0)


@pytest.mark.usefixtures("app_login")
def test_an_error_undoes_the_transaction() -> None:
    async def work(factory: Factory) -> str | None:
        alice = await add_user(factory, "pune")
        with pytest.raises(LookupError):
            async with user_session(factory, alice) as session:
                await session.execute(update(Profile).values(city="x"))
                raise LookupError
        async with user_session(factory, alice) as session:
            return await session.scalar(select(Profile.city))

    assert run(work) == "pune"
