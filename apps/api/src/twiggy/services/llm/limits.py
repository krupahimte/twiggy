"""What keeps us from asking a provider too often, or one that is failing."""

import asyncio
from collections import deque
from collections.abc import Awaitable, Callable
from time import monotonic

WINDOW = 60.0
# This many failures in a row, and nobody asks for a while.
TRIPS = 3
REST = 60.0


class RateWindow:
    """At most `requests` starts in any 60 seconds. The rest wait their turn, in order.

    It counts in this process only, so several servers would each use the whole limit.
    """

    def __init__(
        self,
        requests: int,
        clock: Callable[[], float] = monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        # When the latest requests started, or will start.
        self.starts: deque[float] = deque(maxlen=requests)
        self.clock = clock
        self.sleep = sleep

    async def turn(self, patience: float) -> bool:
        """Wait for a free slot. Returns False at once if that takes longer than `patience`."""
        now = start = self.clock()
        if len(self.starts) == self.starts.maxlen:
            start = max(now, self.starts[0] + WINDOW)
        if start - now > patience:
            return False
        # Taken before the wait, so whoever comes next lines up behind it.
        self.starts.append(start)
        if start > now:
            await self.sleep(start - now)
        return True


class CircuitBreaker:
    """Stops asking after repeated failures, so callers need not wait for the next one."""

    def __init__(self, clock: Callable[[], float] = monotonic) -> None:
        self.clock = clock
        self.failures = 0
        self.resting_until: float | None = None

    def allows(self) -> bool:
        """Whether to ask. After the rest, one request at a time may try again."""
        if self.resting_until is None:
            return True
        now = self.clock()
        if now < self.resting_until:
            return False
        # Others keep waiting until this attempt has shown how it goes.
        self.resting_until = now + REST
        return True

    def resting(self) -> bool:
        """Whether it failed repeatedly a moment ago."""
        return self.resting_until is not None and self.clock() < self.resting_until

    def succeeded(self) -> None:
        self.failures = 0
        self.resting_until = None

    def failed(self) -> None:
        self.failures += 1
        if self.failures >= TRIPS:
            self.resting_until = self.clock() + REST
