"""Every block leaves a record, and a missing record never lets anything through."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID, uuid4

import pytest
import structlog
from pydantic import JsonValue
from sqlalchemy import select

from tests.helpers import Factory, as_app
from twiggy.db.models import GuardrailLog, User
from twiggy.db.session import create_owner_engine
from twiggy.domain.errors import AllergenBlockError, DishNotFoundError
from twiggy.repositories.guardrail_log_repo import GuardrailLogRepo
from twiggy.services.guardrail_service import GuardrailService


async def records(user_id: UUID) -> list[dict[str, Any]]:
    """Read as the table owner, because the API may not."""
    engine = create_owner_engine()
    columns = GuardrailLog.__table__.c
    async with engine.connect() as conn:
        rows = await conn.execute(
            select(columns.request_id, columns.tool, columns.violation_type, columns.payload)
            .where(columns.user_id == user_id)
            .order_by(columns.created_at, columns.id)
        )
        found = [dict(row) for row in rows.mappings()]
    await engine.dispose()
    return found


def watched(error: Exception | None, given: dict[str, JsonValue]) -> list[dict[str, Any]]:
    """Run something that raises `error` under a guard, and return what was recorded."""

    async def work(factory: Factory) -> list[dict[str, Any]]:
        user = User(email=f"{uuid4()}@x.in", password_hash="h")
        async with factory.begin() as session:
            session.add(user)
        service = GuardrailService(GuardrailLogRepo(factory))

        async def attempt() -> None:
            with structlog.contextvars.bound_contextvars(request_id="req-7"):
                async with service.watch(user.id, "add_to_cart", given):
                    if error:
                        raise error

        await expect(error, attempt)
        return await records(user.id)

    return as_app(work)


async def expect(error: Exception | None, attempt: Callable[[], Awaitable[None]]) -> None:
    if error is None:
        await attempt()
        return
    with pytest.raises(type(error)) as caught:
        await attempt()
    assert caught.value is error


@pytest.mark.usefixtures("app_login")
def test_a_block_is_recorded_and_still_raised() -> None:
    block = AllergenBlockError({"allergen": "peanut"})
    given: dict[str, JsonValue] = {"dish_id": "d", "quantity": 2, "nested": {"api_token": "x"}}
    assert watched(block, given) == [
        {
            "request_id": "req-7",
            "tool": "add_to_cart",
            "violation_type": "allergen",
            "payload": {
                "input": {"dish_id": "d", "quantity": 2, "nested": {"api_token": "[redacted]"}},
                "code": "GUARDRAIL_ALLERGEN",
                "details": {"allergen": "peanut"},
            },
        }
    ]


@pytest.mark.usefixtures("app_login")
@pytest.mark.parametrize("error", [None, DishNotFoundError(), LookupError()])
def test_anything_else_is_not_a_block(error: Exception | None) -> None:
    assert watched(error, {}) == []


def test_block_stands_when_it_cannot_be_recorded(monkeypatch: pytest.MonkeyPatch) -> None:
    # Nothing listens on port 1.
    monkeypatch.setenv("DATABASE_URL", "postgresql://app@127.0.0.1:1/twiggy")

    async def work(factory: Factory) -> None:
        service = GuardrailService(GuardrailLogRepo(factory))
        with structlog.testing.capture_logs() as lines, pytest.raises(AllergenBlockError):
            async with asyncio.timeout(20), service.watch(uuid4(), "add_to_cart", {"quantity": 1}):
                raise AllergenBlockError
        (line,) = lines
        assert (line["event"], line["block"]["code"]) == (
            "guardrail_log_failed",
            "GUARDRAIL_ALLERGEN",
        )

    as_app(work)
