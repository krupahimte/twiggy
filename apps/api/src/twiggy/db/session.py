"""Async engine and session factory."""

from sqlalchemy import URL, make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from twiggy.config import database_url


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


def create_engine() -> AsyncEngine:
    # Serverless Postgres closes idle connections, so check one before reusing it.
    return create_async_engine(async_url(database_url()), pool_pre_ping=True)


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    # Objects stay readable after commit; a lazy reload would fail under asyncio.
    return async_sessionmaker(engine, expire_on_commit=False)
