"""Run async database work from plain pytest functions."""

import asyncio
from collections.abc import Awaitable, Callable

from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from twiggy.db.session import create_engine, create_owner_engine, create_session_factory

Factory = async_sessionmaker[AsyncSession]


def rolled_back[T](work: Callable[[AsyncConnection], Awaitable[T]]) -> T:
    """Run `work` as the table owner in a transaction and undo it afterwards."""

    async def go() -> T:
        engine = create_owner_engine()
        try:
            async with engine.connect() as conn:
                return await work(conn)
        finally:
            await engine.dispose()

    return asyncio.run(go())


def as_app[T](work: Callable[[Factory], Awaitable[T]]) -> T:
    """Run `work` with sessions on DATABASE_URL. Its commits stay until the module ends."""

    async def go() -> T:
        engine = create_engine()
        try:
            return await work(create_session_factory(engine))
        finally:
            await engine.dispose()

    return asyncio.run(go())
