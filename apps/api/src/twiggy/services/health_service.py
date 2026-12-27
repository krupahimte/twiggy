"""How the parts that we depend on are doing."""

import asyncio
from collections.abc import Awaitable, Callable
from importlib.metadata import version
from time import monotonic

import structlog

from twiggy.repositories.health_repo import HealthRepo
from twiggy.services.llm_service import LlmService
from twiggy_schemas.system import ComponentState, HealthResponse, LlmHealth, StatusResponse

PATIENCE = 3.0
# Anyone may ask, so many questions must not become many queries.
KEEP = 5.0

log = structlog.stdlib.get_logger(__name__)


class HealthService:
    def __init__(
        self, repo: HealthRepo, llm: LlmService, clock: Callable[[], float] = monotonic
    ) -> None:
        self.repo = repo
        self.llm = llm
        self.clock = clock
        self.last: tuple[float, HealthResponse] | None = None
        self.asking = asyncio.Lock()

    async def check(self) -> HealthResponse:
        async with self.asking:
            if self.last is None or self.clock() - self.last[0] >= KEEP:
                self.last = (self.clock(), await self._look())
            return self.last[1]

    async def status(self) -> StatusResponse:
        """The same for visitors: what it means for them, and not which part is to blame."""
        health = await self.check()
        if "down" in (health.db, health.redis):
            message = "Twiggy isn't working right now. Try again in a few minutes."
        elif health.llm and (health.llm.primary, health.llm.fallback) == ("down", "down"):
            message = "Genie can't answer and orders can't be placed right now. Your cart is safe."
        else:
            # With one language model left, visitors notice nothing.
            return StatusResponse(status="ok", message=None)
        return StatusResponse(status="degraded", message=message)

    async def _look(self) -> HealthResponse:
        db, redis = await asyncio.gather(
            self._state("db", self.repo.ask_postgres), self._state("redis", self.repo.ask_redis)
        )
        primary, fallback = self.llm.available()
        llm = LlmHealth(primary="ok" if primary else "down", fallback="ok" if fallback else "down")
        fine = "down" not in (db, redis, llm.primary, llm.fallback)
        return HealthResponse(
            status="ok" if fine else "degraded",
            version=version("twiggy"),
            db=db,
            redis=redis,
            llm=llm,
        )

    async def _state(self, name: str, ask: Callable[[], Awaitable[None]]) -> ComponentState:
        try:
            async with asyncio.timeout(PATIENCE):
                await ask()
        except Exception as exc:
            # Whatever went wrong is the answer here. The type alone, since a message may hold
            # the address of the server.
            cause = type(exc.__cause__ or exc).__name__
            log.warning("component_down", component=name, reason=cause)
            return "down"
        return "ok"
