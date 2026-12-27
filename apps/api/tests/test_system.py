"""Health, status and metrics, as whoever runs this sees them."""

import asyncio
import json
import re
from typing import Any, cast

import pytest
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from starlette.types import ASGIApp

from tests.browser import Browser, with_app
from tests.helpers import call
from tests.mcp_client import assistant
from tests.test_cart_routes import menu
from tests.test_config import REQUIRED
from tests.test_mcp_tools import refused, use
from tests.test_order_preview import customer
from tests.test_token_routes import new_token
from twiggy.domain.errors import RedisUnavailableError
from twiggy.repositories.health_repo import HealthRepo
from twiggy.services.health_service import KEEP, HealthService
from twiggy.services.llm.limits import REST, TRIPS, CircuitBreaker
from twiggy.services.llm_service import LlmService
from twiggy.telemetry.metrics import as_prometheus, build_meter_provider

SECRET = {"X-Proxy-Secret": REQUIRED["PROXY_SECRET"]}


async def health(app: ASGIApp) -> dict[str, Any]:
    status, _, body = await call(app, "GET", "/health")
    assert status == 200
    found: dict[str, Any] = json.loads(body)
    return found


async def numbers(app: ASGIApp) -> dict[str, float]:
    status, headers, body = await call(app, "GET", "/metrics", SECRET)
    assert status == 200
    assert headers["content-type"].startswith("text/plain; version=0.0.4")
    lines = [line for line in body.decode().splitlines() if not line.startswith("#")]
    # Every line is a name, perhaps labels, and a number.
    assert all(re.fullmatch(r"[a-z_]+(\{.+\})? [0-9.e+-]+", line) for line in lines)
    return {name: float(value) for name, _, value in (line.rpartition(" ") for line in lines)}


def grown(before: dict[str, float], after: dict[str, float], start: str) -> float:
    """How much all series that start like this grew. Other tests in this process count too."""
    return sum(n - before.get(name, 0) for name, n in after.items() if name.startswith(start))


@pytest.mark.usefixtures("app_login")
def test_all_is_well(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        found = await health(app)
        assert found.pop("version")
        assert found == {
            "status": "ok",
            "db": "ok",
            "redis": "ok",
            "llm": {"primary": "ok", "fallback": "ok"},
        }
        assert await Browser(app).send("GET", "/status") == (200, {"status": "ok", "message": None})

    with_app(monkeypatch, work)


@pytest.mark.usefixtures("app_login")
def test_redis_down_is_named_for_us_and_not_for_visitors(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        found = await health(app)
        assert (found["status"], found["db"], found["redis"]) == ("degraded", "ok", "down")
        code, status = await Browser(app).send("GET", "/status")
        assert (code, status["status"]) == (200, "degraded")
        assert "redis" not in status["message"].lower()

    with_app(monkeypatch, work, "redis://127.0.0.1:1/0")


def test_postgres_down_still_gets_an_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://app@127.0.0.1:1/twiggy")

    async def work(app: ASGIApp) -> None:
        found = await health(app)
        assert (found["status"], found["db"], found["redis"]) == ("degraded", "down", "ok")

    with_app(monkeypatch, work)


class Parts:
    """Stands in for Postgres and Redis."""

    def __init__(self) -> None:
        self.asked = 0
        self.broken = False

    async def ask_postgres(self) -> None:
        self.asked += 1

    async def ask_redis(self) -> None:
        if self.broken:
            raise RedisUnavailableError


class Models:
    def __init__(self) -> None:
        self.answers = (True, True)

    def available(self) -> tuple[bool, bool]:
        return self.answers


def test_many_questions_are_one_look_until_it_is_old() -> None:
    parts, models, now = Parts(), Models(), [0.0]
    service = HealthService(cast(HealthRepo, parts), cast(LlmService, models), lambda: now[0])

    async def work() -> None:
        assert {(await one).status for one in [service.check() for _ in range(20)]} == {"ok"}
        assert parts.asked == 1
        parts.broken = True
        assert (await service.check()).redis == "ok"
        now[0] += KEEP
        assert (await service.check()).redis == "down"
        assert parts.asked == 2

    asyncio.run(work())


@pytest.mark.parametrize(
    ("answers", "inside", "outside"),
    [((False, True), "degraded", "ok"), ((False, False), "degraded", "degraded")],
)
def test_visitors_hear_of_language_models_only_when_none_is_left(
    answers: tuple[bool, bool], inside: str, outside: str
) -> None:
    models = Models()
    models.answers = answers
    service = HealthService(cast(HealthRepo, Parts()), cast(LlmService, models))

    async def work() -> None:
        assert (await service.check()).status == inside
        assert (await service.status()).status == outside

    asyncio.run(work())


def test_a_model_rests_only_for_a_while() -> None:
    now = [0.0]
    breaker = CircuitBreaker(lambda: now[0])
    for _ in range(TRIPS):
        assert not breaker.resting()
        breaker.failed()
    assert breaker.resting()
    now[0] += REST
    assert not breaker.resting()


def test_what_never_happened_is_zero_and_not_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        found = await numbers(app)
        assert 'twiggy_voice_confirmations_total{outcome="false_yes"}' in found
        assert 'twiggy_errors_total{code="CONFIRMATION_FOREIGN"}' in found
        assert any('role="fallback"' in name for name in found)

    with_app(monkeypatch, work)


def test_metrics_are_not_public(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        for headers in ({}, {"X-Proxy-Secret": "guess"}):
            status, _, body = await call(app, "GET", "/metrics", headers)
            assert (status, b"twiggy_" in body) == (403, False)

    with_app(monkeypatch, work)


def test_what_assistants_do_is_counted(monkeypatch: pytest.MonkeyPatch, app_login: None) -> None:
    ids = menu(True, idli={}, chikki={"allergens": ["peanut"]})

    async def work(app: ASGIApp) -> None:
        me, _ = await customer(app, allergens=["peanut"])
        token = (await new_token(me))["token"]
        before = await numbers(app)
        async with assistant(app, token) as ai:
            await use(ai, "add_to_cart", dish_id=str(ids["idli"]), quantity=1)
            await refused(ai, "add_to_cart", dish_id=str(ids["chikki"]), quantity=1)
        await call(app, "GET", "/nowhere/sharesecret")
        # Live updates stay open on purpose, and would look like very slow requests.
        await call(app, "GET", f"/events/orders/{ids['idli']}")
        await call(app, "BREW", "/health")
        after = await numbers(app)

        tool = 'twiggy_tool_duration_seconds_count{tool="add_to_cart",outcome='
        assert grown(before, after, f'{tool}"ok"') == 1
        assert grown(before, after, f'{tool}"GUARDRAIL_ALLERGEN"') == 1
        checks = "twiggy_guardrail_checks_total{outcome="
        assert grown(before, after, f'{checks}"allowed"') == 1
        assert grown(before, after, f'{checks}"allergen"') == 1
        assert grown(before, after, 'twiggy_errors_total{code="GUARDRAIL_ALLERGEN"}') == 1
        assert grown(before, after, "twiggy_http_request_duration_seconds_count") >= 4
        assert not any("event" in name for name in after)
        # Neither what callers make up nor who they are may become a label.
        everything = "".join(after)
        assert not re.search(r"sharesecret|BREW|[0-9a-f]{8}-[0-9a-f]{4}|twg_", everything)

    with_app(monkeypatch, work)


def test_buckets_add_up_and_labels_are_escaped() -> None:
    reader = InMemoryMetricReader()
    provider = build_meter_provider("local", [reader], None, {})
    timer = provider.get_meter("test").create_histogram(
        "a.wait", "s", "Waits", explicit_bucket_boundaries_advisory=(1, 2.5)
    )
    for seconds in (0.5, 2, 9):
        timer.record(seconds, {"who": 'a"b\\c\nd'})
    who = r'who="a\"b\\c\nd"'
    assert as_prometheus(reader).splitlines() == [
        "# HELP a_wait_seconds Waits",
        "# TYPE a_wait_seconds histogram",
        f'a_wait_seconds_bucket{{{who},le="1"}} 1',
        f'a_wait_seconds_bucket{{{who},le="2.5"}} 2',
        f'a_wait_seconds_bucket{{{who},le="+Inf"}} 3',
        f"a_wait_seconds_sum{{{who}}} 11.5",
        f"a_wait_seconds_count{{{who}}} 3",
    ]
    provider.shutdown()
