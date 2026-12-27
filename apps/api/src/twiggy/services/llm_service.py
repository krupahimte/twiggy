"""Asking a language model, whichever provider answers."""

import asyncio
import random
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from math import ceil
from time import monotonic

import structlog
from opentelemetry import trace

from twiggy.domain.errors import LlmExhaustedError, LlmUnavailableError
from twiggy.domain.llm import (
    Completion,
    Prompt,
    ProviderBusyError,
    ProviderDownError,
    ProviderError,
    ProviderUnreachableError,
)
from twiggy.repositories.llm_usage_repo import LlmUsageRepo, until_tomorrow
from twiggy.services.llm.limits import CircuitBreaker, RateWindow
from twiggy.services.llm.provider import LONGEST_CALL, Provider
from twiggy.telemetry import metrics

BUSY_RETRY_SECONDS = 60

log = structlog.stdlib.get_logger(__name__)


class DailyCapError(ProviderError):
    reason = "daily_cap"


class QueueFullError(ProviderError):
    """Waiting for our own rate limit would take too long."""

    reason = "queue_full"


class RestingError(ProviderError):
    """It failed repeatedly a moment ago."""

    reason = "resting"


@dataclass(frozen=True)
class Models:
    primary: str
    fallback: str
    # If set, every call uses this model and none fails over.
    pinned: str | None = None

    def route(self, wanted: str | None) -> list[str]:
        """Which models to ask, in order."""
        if self.pinned:
            return [self.pinned]
        return list(dict.fromkeys((wanted or self.primary, self.fallback)))


@dataclass(frozen=True)
class Line:
    """A provider and how much we may use it."""

    provider: Provider
    window: RateWindow
    daily_cap: int
    # From here on, today's use is worth a warning.
    warn_at: int

    @classmethod
    def of(cls, provider: Provider, rpm: int, daily_cap: int, warn_ratio: float) -> "Line":
        return cls(provider, RateWindow(rpm), daily_cap, ceil(daily_cap * warn_ratio))


async def about_a_second() -> None:
    """Not the same for everyone, or all would come back at once."""
    await asyncio.sleep(random.uniform(0.5, 1.5))


class LlmService:
    def __init__(
        self,
        gemini: Line,
        groq: Line,
        models: Models,
        usage: LlmUsageRepo,
        pause: Callable[[], Awaitable[None]] = about_a_second,
    ) -> None:
        self.gemini = gemini
        self.groq = groq
        self.models = models
        self.usage = usage
        self.pause = pause
        # One for each model: often one of Google's is overloaded while another works.
        self.breakers: defaultdict[str, CircuitBreaker] = defaultdict(CircuitBreaker)
        self.tracer = trace.get_tracer(__name__)

    async def complete(
        self, prompt: Prompt, model: str | None = None, within: float = 20
    ) -> Completion:
        """Ask `model`, or the primary one, and then the fallback if there is no usable answer.

        Gives up after `within` seconds. Each model gets an equal part of what is left, and may
        spend half of it waiting for our own rate limit. Never call this in a transaction.
        """
        route = self.models.route(model)
        end = monotonic() + within
        last: ProviderError | None = None
        for i, name in enumerate(route):
            about = {"model": name, "role": "fallback" if i else "first"}
            try:
                answer = await self._ask(name, prompt, (end - monotonic()) / (len(route) - i))
                metrics.llm_calls.add(1, about | {"outcome": "ok"})
                return answer
            except ProviderError as exc:
                last = exc
                metrics.llm_calls.add(1, about | {"outcome": exc.reason})
                log.warning("llm_failed", model=name, reason=exc.reason, detail=str(exc))
        match last:
            case DailyCapError():
                raise LlmExhaustedError(until_tomorrow()) from last
            case ProviderBusyError():
                raise LlmExhaustedError(BUSY_RETRY_SECONDS) from last
        raise LlmUnavailableError from last

    def available(self) -> tuple[bool, bool]:
        """Whether the primary and the fallback model answered lately. Asks neither of them."""
        primary, fallback = self.models.primary, self.models.fallback
        return not self.breakers[primary].resting(), not self.breakers[fallback].resting()

    def _line(self, model: str) -> Line:
        return self.gemini if model.startswith("gemini-") else self.groq

    async def _ask(self, model: str, prompt: Prompt, seconds: float) -> Completion:
        end = monotonic() + seconds
        try:
            return await self._once(model, prompt, end)
        except ProviderDownError:
            # Only this may be over in a second. Another try after a 429 makes things worse.
            await self.pause()
            return await self._once(model, prompt, end)

    async def _once(self, model: str, prompt: Prompt, end: float) -> Completion:
        line, breaker = self._line(model), self.breakers[model]
        if not breaker.allows():
            raise RestingError
        if not await line.window.turn((end - monotonic()) / 2):
            raise QueueFullError
        await self._count(line)
        try:
            answer = await self._send(line.provider, model, prompt, end - monotonic())
        except (ProviderBusyError, ProviderDownError, ProviderUnreachableError):
            breaker.failed()
            raise
        except ProviderError:
            # The provider works. It is the request or this one answer that is at fault.
            breaker.succeeded()
            raise
        breaker.succeeded()
        return answer

    async def _count(self, line: Line) -> None:
        used = await self.usage.take(line.provider.name, line.daily_cap)
        if used is None:
            raise DailyCapError
        if used == line.warn_at:
            log.warning(
                "llm_daily_warning", provider=line.provider.name, used=used, cap=line.daily_cap
            )

    async def _send(
        self, provider: Provider, model: str, prompt: Prompt, seconds: float
    ) -> Completion:
        with self.tracer.start_as_current_span(
            f"ext.{provider.name}.generate",
            kind=trace.SpanKind.CLIENT,
            attributes={"llm.model": model},
            record_exception=False,
            set_status_on_exception=False,
        ) as span:
            try:
                async with asyncio.timeout(min(seconds, LONGEST_CALL)):
                    answer = await provider.send(model, prompt)
            except TimeoutError as exc:
                span.set_attribute("outcome", ProviderUnreachableError.reason)
                raise ProviderUnreachableError("timeout") from exc
            except ProviderError as exc:
                span.set_attribute("outcome", exc.reason)
                raise
            span.set_attributes(
                {
                    "outcome": "ok",
                    "llm.input_tokens": answer.input_tokens,
                    "llm.output_tokens": answer.output_tokens,
                }
            )
            metrics.llm_tokens.add(answer.input_tokens, {"model": model, "direction": "input"})
            metrics.llm_tokens.add(answer.output_tokens, {"model": model, "direction": "output"})
            return answer
