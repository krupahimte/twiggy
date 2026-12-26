"""Remembers delivered orders in the background.

The queue lives in this process, so orders that wait while the server stops are not remembered.
Looking for them later is no option: after a purge, that would bring everything back.
"""

import asyncio

import structlog

from twiggy.domain.errors import UpstreamError
from twiggy.domain.llm import ProviderError
from twiggy.services.memory_service import Job, MemoryService

PAUSES = (5.0, 30.0)

log = structlog.stdlib.get_logger(__name__)


class MemoryWriter:
    def __init__(self, memory: MemoryService, pauses: tuple[float, ...] = PAUSES) -> None:
        self.memory = memory
        self.pauses = pauses

    async def run(self) -> None:
        """Work until cancelled."""
        while True:
            job = await self.memory.queue.get()
            try:
                await self._remember(job)
            except Exception:
                # Later orders should still be remembered.
                log.exception("memory_failed", order_id=str(job[1]))
            finally:
                self.memory.waiting.discard(job)

    async def _remember(self, job: Job) -> None:
        for pause in (*self.pauses, None):
            try:
                await self.memory.remember(*job)
                return
            except (ProviderError, UpstreamError) as exc:
                reason = type(exc).__name__
                log.warning("memory_not_written", order_id=str(job[1]), reason=reason)
                if pause is not None:
                    await asyncio.sleep(pause)
