"""The record of refused changes. The API may add to it but not read it."""

from uuid import UUID

from pydantic import JsonValue
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from twiggy.db import models
from twiggy.db.session import transaction
from twiggy_schemas.enums import ViolationType


class GuardrailLogRepo:
    def __init__(self, factory: async_sessionmaker[AsyncSession]) -> None:
        self.factory = factory

    async def add(
        self,
        user_id: UUID | None,
        request_id: str,
        tool: str,
        violation: ViolationType,
        payload: dict[str, JsonValue],
    ) -> None:
        # A plain insert: adding an ORM object would read the row back, which is not allowed.
        stmt = insert(models.GuardrailLog).values(
            user_id=user_id,
            request_id=request_id,
            tool=tool,
            violation_type=violation.value,
            payload=payload,
        )
        async with transaction(self.factory) as session:
            await session.execute(stmt)
