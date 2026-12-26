"""Async engine and session factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from sqlalchemy import URL, func, make_url, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from twiggy.config import database_url, migration_database_url
from twiggy.domain.errors import DatabaseUnavailableError

# Classes of Postgres error codes: connection, out of resources, shutting down, disk failure.
OUTAGES = {"08", "53", "57", "58"}


def async_url(raw: str) -> URL:
    """Point a standard Postgres URL at asyncpg.

    Hosted providers hand out libpq URLs. asyncpg calls `sslmode` `ssl` and rejects
    `channel_binding`, so both need translating before the driver sees them.
    """
    url = make_url(raw).set(drivername="postgresql+asyncpg")
    query = dict(url.query)
    query.pop("channel_binding", None)
    if sslmode := query.pop("sslmode", None):
        query["ssl"] = sslmode
    return url.set(query=query)


def _engine(url: str) -> AsyncEngine:
    # Serverless Postgres closes idle connections, so check one before reusing it.
    # Errors would otherwise quote the values in a query, such as an email, into the log.
    return create_async_engine(async_url(url), pool_pre_ping=True, hide_parameters=True)


def create_engine() -> AsyncEngine:
    return _engine(database_url())


def create_owner_engine() -> AsyncEngine:
    """Connect as the table owner, who skips row-level security. Never use it for a request."""
    return _engine(migration_database_url())


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    # Objects stay readable after commit; a lazy reload would fail under asyncio.
    return async_sessionmaker(engine, expire_on_commit=False)


@asynccontextmanager
async def transaction(factory: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncSession]:
    """Open a transaction with no user set. Commits on success."""
    try:
        async with factory.begin() as session:
            yield session
    except (OSError, PoolTimeoutError) as exc:
        raise DatabaseUnavailableError from exc
    except DBAPIError as exc:
        # Anything else is our mistake, such as a bad query or a wrong encryption key.
        code = getattr(exc.orig, "sqlstate", None) or ""
        if code[:2] in OUTAGES or exc.connection_invalidated:
            raise DatabaseUnavailableError from exc
        raise


@asynccontextmanager
async def member_session(
    factory: async_sessionmaker[AsyncSession], user_id: UUID | None, participant_id: UUID | None
) -> AsyncIterator[AsyncSession]:
    """Like `user_session`, for a member of a group. A guest has a participant ID and no user."""
    async with transaction(factory) as session:
        for name, value in (("app.user_id", user_id), ("app.participant_id", participant_id)):
            if value:
                await session.execute(select(func.set_config(name, str(value), True)))
        yield session


@asynccontextmanager
async def user_session(
    factory: async_sessionmaker[AsyncSession], user_id: UUID
) -> AsyncIterator[AsyncSession]:
    """Open a transaction in which row-level security sees `user_id`. Commits on success."""
    async with transaction(factory) as session:
        # SET LOCAL, in the form that takes a parameter. It ends with the transaction, so a
        # pooled connection never carries one user into another's request.
        await session.execute(select(func.set_config("app.user_id", str(user_id), True)))
        yield session
