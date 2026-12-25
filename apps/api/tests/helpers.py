"""Run async database work from plain pytest functions."""

import asyncio
from collections.abc import Awaitable, Callable

from sqlalchemy.ext.asyncio import AsyncConnection

from twiggy.db.session import create_owner_engine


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
