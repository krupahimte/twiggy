"""Menus stay fast, also for a restaurant with as many dishes as the whole dataset."""

import asyncio
import time
from decimal import Decimal

import pytest
from seed.load_dataset import main as seed
from starlette.types import ASGIApp

from tests.browser import with_app
from tests.catalog import dish, restaurant, store
from tests.test_token_routes import signed_in

DISHES = 3000
P95_MS = 100


@pytest.mark.usefixtures("app_login")
def test_menu_p95_is_under_100_ms(monkeypatch: pytest.MonkeyPatch) -> None:
    asyncio.run(seed())
    place = restaurant("Huge", "Pune")
    rows = [
        dish(place["id"], f"Dish {n}", rating=Decimal(n % 51) / 10, price_paise=n)
        for n in range(DISHES)
    ]
    store([place], rows)

    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "impatient")
        path = f"/restaurants/{place['id']}/menu?limit=100"

        async def timed(url: str) -> tuple[float, str | None]:
            start = time.perf_counter()
            status, page = await me.send("GET", url)
            assert (status, len(page["items"])) == (200, 100)
            return (time.perf_counter() - start) * 1000, page["next_cursor"]

        def p95(times: list[float]) -> float:
            return sorted(times)[int(len(times) * 0.95)]

        await timed(path)
        cached = [(await timed(path))[0] for _ in range(100)]
        # Matches every dish, and filters are never cached.
        filtered = [(await timed(f"{path}&max_price_paise={DISHES}"))[0] for _ in range(100)]
        # The whole menu, page by page.
        walked: list[float] = []
        cursor: str | None = ""
        while cursor is not None:
            took, cursor = await timed(f"{path}&cursor={cursor}" if cursor else path)
            walked.append(took)
        assert len(walked) == DISHES / 100
        results = {"cached": p95(cached), "filtered": p95(filtered), "walked": p95(walked)}
        print(f"p95 in ms: {results}, whole menu: {sum(walked):.0f} ms")
        assert max(results.values()) < P95_MS, results

    with_app(monkeypatch, work)
