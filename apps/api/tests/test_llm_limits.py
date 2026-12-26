"""Waiting for our own rate limit, and leaving a failing provider alone."""

import asyncio

import pytest

from twiggy.services.llm.limits import CircuitBreaker, RateWindow


class Clock:
    """Time that passes only when someone sleeps."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_the_window_queues_and_drops_nobody() -> None:
    clock = Clock()
    waits: list[float] = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    async def go() -> None:
        window = RateWindow(3, clock, sleep)
        assert all(await asyncio.gather(*(window.turn(600) for _ in range(8))))

    asyncio.run(go())
    # Three start at once, three a minute later, and two after that.
    assert waits == [60, 60, 60, 120, 120]


def test_the_window_slides() -> None:
    clock = Clock()
    starts: list[float] = []

    async def sleep(seconds: float) -> None:
        clock.now += seconds

    async def go() -> None:
        window = RateWindow(4, clock, sleep)
        for gap in [0, 25, 10, 0, 0, 3, 0, 30, 0, 0, 0, 70, 0, 0, 0, 0]:
            clock.now += gap
            assert await window.turn(600)
            starts.append(clock.now)

    asyncio.run(go())
    for start in starts:
        assert sum(start <= other < start + 60 for other in starts) <= 4
    # The fifth waits for the first to leave the window, not for a full minute.
    assert starts[4] == starts[0] + 60


def test_an_impatient_caller_leaves_without_a_slot() -> None:
    clock = Clock()

    async def sleep(seconds: float) -> None:
        clock.now += seconds

    async def go() -> None:
        window = RateWindow(1, clock, sleep)
        assert await window.turn(0)
        assert not await window.turn(5)
        assert clock.now == 1000
        clock.now += 58
        assert await window.turn(5)
        assert clock.now == 1060

    asyncio.run(go())


def test_the_breaker_opens_after_three_failures_in_a_row() -> None:
    clock = Clock()
    breaker = CircuitBreaker(clock)
    for failed in (True, True, False, True, True):
        assert breaker.allows()
        if failed:
            breaker.failed()
        else:
            breaker.succeeded()
    assert breaker.allows()
    breaker.failed()
    assert not breaker.allows()
    clock.now += 59.9
    assert not breaker.allows()


@pytest.mark.parametrize("works", [True, False])
def test_one_request_tries_again_after_a_minute(works: bool) -> None:
    clock = Clock()
    breaker = CircuitBreaker(clock)
    for _ in range(3):
        breaker.failed()
    clock.now += 60
    assert breaker.allows()
    # The rest wait to see how that one goes.
    assert not breaker.allows()
    if works:
        breaker.succeeded()
        assert breaker.allows() and breaker.allows()
    else:
        breaker.failed()
        clock.now += 59
        assert not breaker.allows()
        clock.now += 1
        assert breaker.allows()
