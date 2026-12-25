import asyncio
from datetime import UTC, datetime

import pytest

from twiggy.db.models import MemoryEmbedding, User
from twiggy.db.session import create_engine, create_session_factory

pytestmark = pytest.mark.usefixtures("migrated")


def test_models_round_trip_through_the_session() -> None:
    old = datetime(2020, 1, 1, tzinfo=UTC)
    vector = [i / 1024 for i in range(768)]

    async def work() -> None:
        engine = create_engine()
        try:
            async with create_session_factory(engine)() as session:
                user = User(email="a@x.in", password_hash="h", updated_at=old)
                session.add(user)
                await session.flush()
                memory = MemoryEmbedding(user_id=user.id, summary="usual", embedding=vector)
                session.add(memory)
                user.password_hash = "h2"
                await session.commit()

                assert user.id.version == 7
                assert user.updated_at > old
                await session.refresh(memory)
                # pgvector stores 32-bit floats, which hold about seven digits.
                assert memory.embedding == pytest.approx(vector, rel=1e-6)
        finally:
            await engine.dispose()

    asyncio.run(work())
