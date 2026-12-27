"""Run the real API for the browser tests, on a fresh database with the full dataset.

Run it from apps/api with: uv run python -m tests.serve_e2e
"""

import asyncio
import os
import time
from unittest.mock import patch
from uuid import UUID

import uvicorn
from alembic import command
from seed.load_dataset import main as load_seed
from sqlalchemy import make_url, text
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from tests import genie
from tests.conftest import ALEMBIC, SERVER, _admin
from tests.helpers import REDIS_URL
from tests.llm import FakeProviders
from tests.test_config import REQUIRED
from twiggy.db.session import create_owner_engine
from twiggy.main import create_app

DATABASE = "twiggy_e2e"


async def _create() -> None:
    # Left over from the last run, which was stopped rather than ended.
    await _admin(f"DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)")
    await _admin(f"CREATE DATABASE {DATABASE}")


class Trouble:
    """The real API, plus paths with which a browser test can cause trouble or look into it.

    Each concerns one order or voice session only, because other tests run at the same time.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.streams: dict[str, set[asyncio.Task[None]]] = {}
        self.down_until: dict[str, float] = {}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        match scope.get("path", "").split("/"):
            case ["", "test", "expire", confirmation_id]:
                await self._expire(UUID(confirmation_id))
            case ["", "test", "turns", voice_session_id]:
                turns = await self._turns(UUID(voice_session_id))
                await JSONResponse(turns)(scope, receive, send)
                return
            case ["", "test", "cut", order_id, seconds]:
                self.down_until[order_id] = time.monotonic() + float(seconds)
                for stream in self.streams.get(order_id, set()):
                    stream.cancel()
            case ["", "events", "orders", order_id]:
                await self._watch(order_id, scope, receive, send)
                return
            case _:
                await self.app(scope, receive, send)
                return
        await PlainTextResponse("done")(scope, receive, send)

    async def _watch(self, order_id: str, scope: Scope, receive: Receive, send: Send) -> None:
        if time.monotonic() < self.down_until.get(order_id, 0):
            await PlainTextResponse("down", status_code=503)(scope, receive, send)
            return
        stream = asyncio.create_task(self._follow(scope, receive, send))
        streams = self.streams.setdefault(order_id, set())
        streams.add(stream)
        try:
            # A cut stream ends without its last bytes, just as when the network fails.
            await asyncio.wait([stream])
        finally:
            stream.cancel()
            streams.discard(stream)

    async def _follow(self, scope: Scope, receive: Receive, send: Send) -> None:
        await self.app(scope, receive, send)

    @staticmethod
    async def _turns(voice_session_id: UUID) -> list[dict[str, object]]:
        engine = create_owner_engine()
        async with engine.connect() as conn:
            rows = await conn.execute(
                text(
                    "SELECT source, turn_index, user_message, final_output, tool_calls "
                    "FROM session_logs WHERE voice_session_id = :id ORDER BY turn_index"
                ),
                {"id": voice_session_id},
            )
            found = [dict(row) for row in rows.mappings()]
        await engine.dispose()
        return found

    @staticmethod
    async def _expire(confirmation_id: UUID) -> None:
        engine = create_owner_engine()
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "UPDATE confirmations SET created_at = created_at - interval '3 minutes', "
                    "expires_at = expires_at - interval '3 minutes' WHERE id = :id"
                ),
                {"id": confirmation_id},
            )
        await engine.dispose()


def main() -> None:
    asyncio.run(_create())
    url = make_url(SERVER).set(database=DATABASE)
    os.environ |= REQUIRED | {
        "TWIGGY_ENV": "local",
        "REDIS_URL": REDIS_URL,
        "MIGRATION_DATABASE_URL": url.render_as_string(hide_password=False),
        "DATABASE_URL": url.set(username="app").render_as_string(hide_password=False),
        "ALLOWED_ORIGINS": os.environ["E2E_ORIGIN"],
        "PROXY_SECRET": os.environ["PROXY_SECRET"],
        # Slow enough to see each step, and fast enough to wait for the last one.
        "ORDER_STEP_SECONDS": "2",
        # All tests share one count.
        "LLM_RATE_LIMIT_GEMINI_RPM": "1000000",
        "LLM_RATE_LIMIT_GROQ_RPM": "1000000",
        "LLM_DAILY_CAP_GEMINI": "1000000",
        "LLM_DAILY_CAP_EMBEDDING": "1000000",
        "VOICE_DAILY_CAP_STT": "1000000",
    }
    command.upgrade(ALEMBIC, "head")
    asyncio.run(_admin("ALTER ROLE app LOGIN"))
    asyncio.run(load_seed())
    port = int(os.environ["E2E_API_PORT"])
    with patch("twiggy.main.create_http", FakeProviders(genie.answer).client):
        uvicorn.run(lambda: Trouble(create_app()), factory=True, port=port, log_config=None)


if __name__ == "__main__":
    main()
