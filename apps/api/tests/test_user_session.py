"""The per-request session, over a real login as the limited role."""

from uuid import UUID

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError

from tests.helpers import Factory, as_app
from twiggy.db.models import Profile, User
from twiggy.db.session import user_session
from twiggy.domain.ids import uuid7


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

    assert as_app(work) == (["pune"], 0, "app")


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
    assert as_app(work) == (True, 1, 0)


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

    assert as_app(work) == "pune"


@pytest.mark.usefixtures("app_login")
def test_query_errors_do_not_quote_the_values() -> None:
    async def work(factory: Factory) -> str:
        with pytest.raises(DBAPIError) as caught:
            async with factory.begin() as session:
                await session.execute(
                    text("INSERT INTO users (email, nope) VALUES (:email, 1)"),
                    {"email": "private@x.in"},
                )
        return str(caught.value)

    assert "private@x.in" not in as_app(work)
