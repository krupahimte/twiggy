"""What Genie remembers about each user's past orders.

Nice to have, and never worth an error: if anything here fails, Genie just remembers less.
"""

import asyncio
from collections import OrderedDict
from uuid import UUID

import structlog

from twiggy.domain.errors import TwiggyError
from twiggy.domain.llm import ProviderError
from twiggy.domain.memory import summarize
from twiggy.repositories.llm_usage_repo import LlmUsageRepo
from twiggy.repositories.memory_repo import MemoryRepo
from twiggy.services.llm.embeddings import GeminiEmbedder

TOP = 5
# Someone waits for this answer. Writing has more time.
QUERY_SECONDS = 3.0
WRITE_SECONDS = 5.0
LONGEST_QUEUE = 1000
CACHED = 256

log = structlog.stdlib.get_logger(__name__)

type Job = tuple[UUID, UUID]


class DailyCapError(ProviderError):
    reason = "daily_cap"


class MemoryService:
    def __init__(
        self, memories: MemoryRepo, embedder: GeminiEmbedder, usage: LlmUsageRepo, daily_cap: int
    ) -> None:
        self.memories = memories
        self.embedder = embedder
        self.usage = usage
        self.daily_cap = daily_cap
        self.queue: asyncio.Queue[Job] = asyncio.Queue(LONGEST_QUEUE)
        # Jobs not done yet. A purge takes the user's out, and the worker then skips them.
        self.waiting: set[Job] = set()
        self.writing = asyncio.Lock()
        # A chat asks for its first message again with every reply.
        self.queries: OrderedDict[str, list[float]] = OrderedDict()

    def delivered(self, user_id: UUID, order_id: UUID) -> None:
        """Remember this order soon. Never waits, because the delivery must not."""
        try:
            self.queue.put_nowait((user_id, order_id))
        except asyncio.QueueFull:
            log.warning("memory_dropped", order_id=str(order_id))
            return
        self.waiting.add((user_id, order_id))

    async def remember(self, user_id: UUID, order_id: UUID) -> None:
        """Put one order into words and store it with its vector. Raises what went wrong."""
        order = await self.memories.past_order(user_id, order_id)
        if order is None or (user_id, order_id) not in self.waiting:
            return
        summary = summarize(order)
        await self._count()
        try:
            async with asyncio.timeout(WRITE_SECONDS):
                vector = await self.embedder.document(summary)
        except TimeoutError as exc:
            raise ProviderTimeoutError from exc
        async with self.writing:
            # The user may have asked to be forgotten in the meantime.
            if (user_id, order_id) in self.waiting:
                await self.memories.add(user_id, order_id, summary, vector)

    async def recall(self, user_id: UUID, text: str) -> list[str]:
        """Return what fits this text best. Empty if there is nothing, or if anything fails."""
        try:
            async with asyncio.timeout(QUERY_SECONDS):
                if not await self.memories.has_any(user_id):
                    return []
                return await self.memories.nearest(user_id, await self._query(text), TOP)
        except (TimeoutError, ProviderError, TwiggyError) as exc:
            log.warning("memory_recall_failed", reason=type(exc).__name__)
            return []

    async def purge(self, user_id: UUID) -> int:
        async with self.writing:
            self.waiting = {job for job in self.waiting if job[0] != user_id}
            return await self.memories.purge(user_id)

    async def _query(self, text: str) -> list[float]:
        if (known := self.queries.get(text)) is not None:
            self.queries.move_to_end(text)
            return known
        await self._count()
        vector = await self.embedder.query(text)
        self.queries[text] = vector
        if len(self.queries) > CACHED:
            self.queries.popitem(last=False)
        return vector

    async def _count(self) -> None:
        if await self.usage.take("gemini-embedding", self.daily_cap) is None:
            raise DailyCapError


class ProviderTimeoutError(ProviderError):
    reason = "timeout"
