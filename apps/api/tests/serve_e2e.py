"""Run the real API for the browser tests, on a fresh database with the full dataset.

Run it from apps/api with: uv run python -m tests.serve_e2e
"""

import asyncio
import os
from unittest.mock import patch

import uvicorn
from alembic import command
from seed.load_dataset import main as load_seed
from sqlalchemy import make_url

from tests import genie
from tests.conftest import ALEMBIC, SERVER, _admin
from tests.helpers import REDIS_URL
from tests.llm import FakeProviders
from tests.test_config import REQUIRED
from twiggy.main import create_app

DATABASE = "twiggy_e2e"


async def _create() -> None:
    # Left over from the last run, which was stopped rather than ended.
    await _admin(f"DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)")
    await _admin(f"CREATE DATABASE {DATABASE}")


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
    }
    command.upgrade(ALEMBIC, "head")
    asyncio.run(_admin("ALTER ROLE app LOGIN"))
    asyncio.run(load_seed())
    port = int(os.environ["E2E_API_PORT"])
    with patch("twiggy.main.create_http", FakeProviders(genie.answer).client):
        uvicorn.run(create_app, factory=True, port=port, log_config=None)


if __name__ == "__main__":
    main()
