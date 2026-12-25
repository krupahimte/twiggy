"""What callers see when Postgres or Redis cannot be reached."""

import asyncio

import pytest
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.exc import OperationalError, ProgrammingError
from starlette.types import ASGIApp

from tests.browser import Browser, with_app
from tests.helpers import Factory, as_app
from tests.test_config import REQUIRED
from twiggy.db.session import create_owner_engine, transaction
from twiggy.domain.errors import DatabaseUnavailableError
from twiggy.transport.cookies import csrf_token

LOGIN = {"email": "nobody@x.in", "password": "Mango-lassi-42"}


def test_postgres_down_is_a_502(monkeypatch: pytest.MonkeyPatch) -> None:
    # Nothing listens on port 1.
    monkeypatch.setenv("DATABASE_URL", "postgresql://app@127.0.0.1:1/twiggy")

    async def work(app: ASGIApp) -> None:
        status, error = await Browser(app).send("POST", "/auth/login", LOGIN)
        assert (status, error["error"]["code"]) == (502, "UPSTREAM_DB_UNAVAILABLE")
        assert error["error"]["details"] == {}

    with_app(monkeypatch, work)


def test_redis_down_is_a_502_that_keeps_the_cookies(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://app@127.0.0.1:1/twiggy")
    session_id, secret = SecretStr("mine"), SecretStr(REQUIRED["SESSION_SECRET"])

    async def work(app: ASGIApp) -> None:
        async def attempt(method: str, path: str) -> None:
            me = Browser(app)
            me.cookies = {"twg_session": "mine", "twg_csrf": csrf_token(session_id, secret)}
            before = dict(me.cookies)
            status, error = await me.send(method, path)
            assert (status, error["error"]["code"]) == (502, "UPSTREAM_REDIS_UNAVAILABLE")
            assert me.cookies == before

        await asyncio.gather(attempt("GET", "/me"), attempt("POST", "/auth/logout"))

    with_app(monkeypatch, work, "redis://127.0.0.1:1/0")


@pytest.mark.usefixtures("app_login")
def test_full_and_lost_connections_are_outages_but_a_bad_query_is_not() -> None:
    async def owner(sql: str) -> None:
        engine = create_owner_engine()
        async with engine.begin() as conn:
            await conn.execute(text(sql))
        await engine.dispose()

    async def lost(factory: Factory) -> None:
        async with transaction(factory) as session:
            pid = await session.scalar(text("SELECT pg_backend_pid()"))
            await owner(f"SELECT pg_terminate_backend({pid})")
            await session.execute(text("SELECT 1"))

    async def simple(factory: Factory, sql: str) -> None:
        async with transaction(factory) as session:
            await session.execute(text(sql))

    async def work(factory: Factory) -> None:
        with pytest.raises(DatabaseUnavailableError):
            await lost(factory)
        with pytest.raises(ProgrammingError):
            await simple(factory, "SELECT nope")
        with pytest.raises(OperationalError, match="Wrong key"):
            await simple(factory, "SELECT pgp_sym_decrypt(pgp_sym_encrypt('x', 'a'), 'b')")
        # The next request gets a fresh connection.
        await simple(factory, "SELECT 1")

    async def refused(factory: Factory) -> None:
        with pytest.raises(DatabaseUnavailableError):
            await simple(factory, "SELECT 1")

    limit = (
        "DO $$ BEGIN EXECUTE format("
        "'ALTER DATABASE %I CONNECTION LIMIT {}', current_database()); END $$"
    )
    as_app(work)
    asyncio.run(owner(limit.format(0)))
    as_app(refused)
