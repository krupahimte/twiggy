"""Give each test run its own database, so no existing data is ever touched."""

import asyncio
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import create_async_engine

from twiggy.config import database_url
from twiggy.db.session import async_url, create_owner_engine

SERVER = os.environ.get("TEST_DATABASE_URL", "postgresql://postgres@localhost:5432/postgres")
ALEMBIC = Config(str(Path(__file__).parents[1] / "alembic.ini"))

Migrate = Callable[[str], None]


async def _admin(sql: str) -> None:
    engine = create_async_engine(async_url(SERVER), isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            await conn.execute(text(sql))
    finally:
        await engine.dispose()


@contextmanager
def _database() -> Iterator[None]:
    name = f"twiggy_test_{uuid4().hex[:12]}"
    asyncio.run(_admin(f"CREATE DATABASE {name}"))
    try:
        with pytest.MonkeyPatch.context() as patch:
            url = make_url(SERVER).set(database=name)
            for variable in ("DATABASE_URL", "MIGRATION_DATABASE_URL"):
                patch.setenv(variable, url.render_as_string(hide_password=False))
            yield
    finally:
        asyncio.run(_admin(f"DROP DATABASE {name} WITH (FORCE)"))


@pytest.fixture(scope="module")
def migrated() -> Iterator[None]:
    with _database():
        command.upgrade(ALEMBIC, "head")
        yield


@pytest.fixture
def migrate() -> Iterator[Migrate]:
    def go(target: str) -> None:
        if target == "base":
            command.downgrade(ALEMBIC, target)
        else:
            command.upgrade(ALEMBIC, target)

    with _database():
        yield go


@pytest.fixture
def app_login(migrated: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """Point DATABASE_URL at the limited role, so row-level security applies."""

    async def allow() -> None:
        engine = create_owner_engine()
        async with engine.begin() as conn:
            await conn.exec_driver_sql("ALTER ROLE app LOGIN")
        await engine.dispose()

    asyncio.run(allow())
    url = make_url(database_url()).set(username="app")
    monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
