"""Run async database work from plain pytest functions."""

import asyncio
import os
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message

from twiggy.db.redis import create_redis
from twiggy.db.session import create_engine, create_owner_engine, create_session_factory

REDIS_URL = os.environ.get("TEST_REDIS_URL", "redis://127.0.0.1:6379/15")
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


@asynccontextmanager
async def open_redis(url: str = REDIS_URL) -> AsyncIterator[Redis]:
    """Session keys are random, so tests sharing a server do not collide."""
    redis = create_redis(url)
    try:
        yield redis
    finally:
        await redis.aclose()


async def call(
    app: ASGIApp,
    method: str,
    path: str,
    headers: dict[str, str] | None = None,
    body: bytes = b"",
    client: str = "192.0.2.1",
) -> tuple[int, Headers, bytes]:
    """Send one request straight to an app and return the status, headers and body."""
    path, _, query = path.partition("?")
    sent: list[Message] = []

    async def receive() -> Message:
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message: Message) -> None:
        sent.append(message)

    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "query_string": query.encode(),
        "client": (client, 50000),
        "headers": [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()],
    }
    await app(scope, receive, send)
    content = b"".join(m.get("body", b"") for m in sent[1:])
    return sent[0]["status"], Headers(raw=sent[0]["headers"]), content
