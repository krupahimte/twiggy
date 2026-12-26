"""Which provider answers, and what callers see when none does."""

import asyncio
from collections.abc import Awaitable, Callable
from uuid import uuid4

import pytest
from pydantic import SecretStr
from redis.asyncio import Redis
from structlog.testing import capture_logs

from tests.helpers import open_redis
from tests.llm import FakeProviders, Reply
from twiggy.domain.errors import LlmExhaustedError, LlmUnavailableError, RedisUnavailableError
from twiggy.domain.llm import Completion, Prompt, UserMessage
from twiggy.repositories.llm_usage_repo import LlmUsageRepo
from twiggy.services.llm.gemini import Gemini
from twiggy.services.llm.groq import Groq
from twiggy.services.llm_service import Line, LlmService, Models

FLASH, LITE, OSS = "gemini-3.8-flash", "gemini-3.5-flash-lite", "openai/gpt-oss-120b"
HI = Prompt(system="", messages=(UserMessage("say hi"),))


async def no_pause() -> None:
    pass


def run[T](
    reply: Reply,
    work: Callable[[LlmService, FakeProviders], Awaitable[T]],
    *,
    rpm: int = 1000,
    caps: tuple[int, int] = (1000, 1000),
    pinned: str | None = None,
    redis_url: str | None = None,
) -> T:
    """Run `work` with fresh counters, because the tests share a Redis."""

    async def go(redis: Redis) -> T:
        fake = FakeProviders(reply)
        async with fake.client() as http:
            gemini, groq = Gemini(http, SecretStr("a")), Groq(http, SecretStr("b"))
            gemini.name, groq.name = (f"{name}-{uuid4().hex}" for name in ("gemini", "groq"))
            service = LlmService(
                Line.of(gemini, rpm, caps[0], 0.8),
                Line.of(groq, rpm, caps[1], 0.8),
                Models(FLASH, OSS, pinned),
                LlmUsageRepo(redis),
                no_pause,
            )
            return await work(service, fake)

    async def opened() -> T:
        async with open_redis(redis_url) if redis_url else open_redis() as redis:
            return await go(redis)

    return asyncio.run(opened())


def failing(**status: int) -> Reply:
    """Let Gemini or Groq answer with an error."""

    def reply(model: str, body: object) -> tuple[int, str]:
        return status.get("gemini" if model.startswith("gemini-") else "groq", 200), "hi"

    return reply


def test_the_primary_model_answers() -> None:
    async def work(llm: LlmService, fake: FakeProviders) -> Completion:
        answer = await llm.complete(HI)
        assert fake.asked == [FLASH]
        await llm.complete(HI, LITE)
        assert fake.asked == [FLASH, LITE]
        return answer

    answer = run(failing(), work)
    assert (answer.text, answer.model) == ("hi", FLASH)


def test_gemini_429_goes_to_groq_and_soon_skips_gemini() -> None:
    async def work(llm: LlmService, fake: FakeProviders) -> None:
        for _ in range(5):
            assert (await llm.complete(HI)).model == OSS
        # A 429 is not tried twice, and after three the breaker is open.
        assert fake.asked == [FLASH, OSS] * 3 + [OSS] * 2
        # Google's other model has its own breaker.
        await llm.complete(HI, LITE)
        assert fake.asked[-2:] == [LITE, OSS]

    run(failing(gemini=429), work)


def test_a_server_error_is_tried_twice() -> None:
    async def work(llm: LlmService, fake: FakeProviders) -> None:
        assert (await llm.complete(HI)).model == OSS
        assert fake.asked == [FLASH, FLASH, OSS]

    run(failing(gemini=503), work)


@pytest.mark.parametrize("status", [400, 401, 404])
def test_a_refusal_fails_over_without_opening_the_breaker(status: int) -> None:
    async def work(llm: LlmService, fake: FakeProviders) -> None:
        for _ in range(4):
            assert (await llm.complete(HI)).model == OSS
        assert fake.asked == [FLASH, OSS] * 4

    run(failing(gemini=status), work)


def test_a_silent_provider_is_given_up() -> None:
    class Slow(Gemini):
        async def send(self, model: str, prompt: Prompt) -> Completion:
            await asyncio.sleep(30)
            raise AssertionError

    async def work(llm: LlmService, fake: FakeProviders) -> None:
        slow = Slow(llm.gemini.provider.http, SecretStr("a"))  # type: ignore[attr-defined]  # a Gemini
        slow.name = llm.gemini.provider.name
        llm.gemini = Line.of(slow, 10, 10, 0.8)
        async with asyncio.timeout(1):
            assert (await llm.complete(HI, within=0.4)).model == OSS

    run(failing(), work)


def test_both_down() -> None:
    async def work(llm: LlmService, fake: FakeProviders) -> None:
        with pytest.raises(LlmUnavailableError):
            await llm.complete(HI)

    run(failing(gemini=503, groq=503), work)


def test_groq_stops_at_its_cap_and_nobody_else_is_asked() -> None:
    async def work(llm: LlmService, fake: FakeProviders) -> None:
        for _ in range(3):
            await llm.complete(HI)
        fake.asked.clear()
        with pytest.raises(LlmExhaustedError) as caught:
            await llm.complete(HI)
        assert OSS not in fake.asked
        assert 0 < caught.value.retry_after <= 86_401

    run(failing(gemini=429), work, caps=(1000, 3))


def test_a_cap_holds_for_simultaneous_requests() -> None:
    async def work(llm: LlmService, fake: FakeProviders) -> None:
        answers = await asyncio.gather(*(llm.complete(HI) for _ in range(20)))
        assert fake.asked.count(FLASH) == 7
        assert sum(answer.model == OSS for answer in answers) == 13

    run(failing(), work, caps=(7, 1000))


def test_one_warning_at_80_percent() -> None:
    async def work(llm: LlmService, fake: FakeProviders) -> list[int]:
        warned = []
        for i in range(1, 11):
            with capture_logs() as logs:
                await llm.complete(HI)
            warned += [i for entry in logs if entry["event"] == "llm_daily_warning"]
        return warned

    assert run(failing(), work, caps=(10, 10)) == [8]


def test_pinned_never_leaves_its_model() -> None:
    async def work(llm: LlmService, fake: FakeProviders) -> None:
        with pytest.raises(LlmExhaustedError):
            await llm.complete(HI)
        with pytest.raises(LlmExhaustedError):
            await llm.complete(HI, LITE)
        assert set(fake.asked) == {FLASH}

    run(failing(gemini=429), work, pinned=FLASH)


def test_a_full_queue_goes_to_the_other_provider() -> None:
    async def work(llm: LlmService, fake: FakeProviders) -> None:
        models = [(await llm.complete(HI)).model for _ in range(4)]
        assert models == [FLASH, FLASH, OSS, OSS]
        with pytest.raises(LlmUnavailableError):
            await llm.complete(HI)
        # Our own limit says nothing about the provider's health.
        assert llm.breakers[FLASH].failures == 0

    run(failing(), work, rpm=2)


def test_without_redis_nothing_is_counted_so_nothing_is_asked() -> None:
    async def work(llm: LlmService, fake: FakeProviders) -> None:
        with pytest.raises(RedisUnavailableError):
            await llm.complete(HI)
        assert fake.asked == []

    run(failing(), work, redis_url="redis://127.0.0.1:1/0")


def test_logs_do_not_quote_the_prompt() -> None:
    async def work(llm: LlmService, fake: FakeProviders) -> None:
        with capture_logs() as logs:
            await llm.complete(Prompt(system="", messages=(UserMessage("allergic to peanut"),)))
        assert "llm_failed" in [entry["event"] for entry in logs]
        assert "peanut" not in str(logs)

    run(failing(gemini=400), work)
