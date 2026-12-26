"""What Genie remembers: only the user's own orders, the fitting ones first, until they purge it."""

import asyncio
import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import insert, select, text
from starlette.types import ASGIApp

from tests.browser import Browser, with_app
from tests.helpers import call
from tests.llm import FakeProviders, meaning
from tests.test_bearer import bearer
from tests.test_cart_routes import menu
from tests.test_cart_service import owner
from tests.test_config import REQUIRED
from tests.test_order_place import place, previewed
from tests.test_order_preview import customer, fill, rows
from tests.test_token_routes import new_token
from twiggy.db.models import MemoryEmbedding
from twiggy.domain.memory import PastOrder, summarize
from twiggy.workers import memory_writer
from twiggy.workers.order_simulator import OrderSimulator

DISHES: dict[str, dict[str, Any]] = {
    "Mutton Biryani": {},
    "Paneer Tikka": {},
    "Gulab Jamun": {},
    "Masala Dosa": {},
    "Hakka Noodles": {},
    "Fish Curry": {},
    "Veg Momos": {},
}
SECRET = REQUIRED["PROXY_SECRET"]
TOKENS: dict[Browser, str] = {}


@pytest.fixture(autouse=True)
def still(app_login: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """Orders move only when the test says so, and failed writes are tried again at once."""

    async def idle(self: object) -> None:
        await asyncio.Event().wait()

    monkeypatch.setattr(OrderSimulator, "run", idle)
    monkeypatch.setattr(memory_writer.MemoryWriter.__init__, "__defaults__", ((0.0, 0.0),))


def state(app: Any) -> Any:
    return app.app.state


async def order(me: Browser, dish_id: str) -> UUID:
    await fill(me, dish_id)
    status, placed = await place(me, await previewed(me))
    assert status == 201
    return UUID(placed["id"])


async def deliver(app: ASGIApp, user_id: UUID, order_id: UUID, steps: int = 4) -> None:
    for _ in range(steps):
        await state(app).order_service.advance(user_id, order_id, timedelta(0))


async def written(app: ASGIApp) -> None:
    """Wait until the worker has nothing left to do."""
    async with asyncio.timeout(20):
        while state(app).memory_service.waiting:
            await asyncio.sleep(0.02)


async def token_of(me: Browser) -> str:
    """One token for each user, because a second one would need another name."""
    if me not in TOKENS:
        TOKENS[me] = bearer((await new_token(me))["token"])
    return TOKENS[me]


async def recall(app: ASGIApp, me: Browser, words: str) -> list[str]:
    token = await token_of(me)
    headers = {
        "Authorization": token,
        "X-Proxy-Secret": SECRET,
        "Content-Type": "application/json",
    }
    body = json.dumps({"text": words}).encode()
    status, _, content = await call(app, "POST", "/internal/agent/memories", headers, body)
    assert status == 200
    found: list[str] = json.loads(content)["memories"]
    return found


async def stored(user_id: UUID) -> list[Any]:
    return await rows(select(MemoryEmbedding.id).where(MemoryEmbedding.user_id == user_id))


def test_an_order_in_words() -> None:
    order = PastOrder(
        restaurant="Dosa Hub",
        cuisine="South Indian",
        city="Pune",
        dishes=(("Masala Dosa", 2), ("Filter Coffee", 1)),
        total_paise=46050,
        # Already Sunday morning in India.
        placed_at=datetime(2026, 12, 26, 20, 0, tzinfo=UTC),
    )
    assert summarize(order) == (
        "Ordered 2 x Masala Dosa, 1 x Filter Coffee from Dosa Hub (South Indian, Pune) "
        "for dinner on Sunday, 27 December 2026. Total: 460.50 rupees."
    )


def test_a_returning_user_is_remembered(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(True, **DISHES)
    providers = FakeProviders()

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        assert await recall(app, me, "what's good?") == []
        # Nothing to compare with, so no call was spent on the question.
        assert providers.embedded == []
        for name in ("Mutton Biryani", "Paneer Tikka", "Gulab Jamun"):
            await deliver(app, user_id, await order(me, ids[name]))
        await written(app)
        found = await recall(app, me, "what's good?")
        assert len(found) == 3
        for name in ("Mutton Biryani", "Paneer Tikka", "Gulab Jamun"):
            assert sum(name in memory for memory in found) == 1

        # With more than five, those that fit must win.
        for name in ("Masala Dosa", "Hakka Noodles", "Fish Curry", "Veg Momos"):
            await deliver(app, user_id, await order(me, ids[name]))
        await written(app)
        for name in DISHES:
            found = await recall(app, me, f"my usual {name.lower()} please")
            assert len(found) == 5
            assert name in found[0]
        # Asked again with each reply, but embedded once.
        before = len(providers.embedded)
        await recall(app, me, "my usual veg momos please")
        assert len(providers.embedded) == before

    with_app(monkeypatch, work, providers=providers)
    assert providers.embedded[0].startswith("title: none | text: Ordered 1 x Mutton Biryani")
    assert "task: search result | query: what's good?" in providers.embedded


@pytest.fixture
def prefers_vector_index(app_login: None) -> Iterator[None]:
    """Make Postgres use the index on vectors wherever it can, as it would with more rows."""

    def change(what: str) -> None:
        for name in ("enable_seqscan", "enable_bitmapscan", "enable_sort"):
            sql = f"ALTER DATABASE %I {what.format(name)}"
            run = f"DO $$ BEGIN EXECUTE format('{sql}', current_database()); END $$"
            asyncio.run(owner(text(run)))

    change("SET {} = off")
    yield
    change("RESET {}")


@pytest.mark.usefixtures("prefers_vector_index")
def test_nobody_is_told_about_someone_elses_orders(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(True, **DISHES)

    async def work(app: ASGIApp) -> None:
        (alice, alice_id), (bob, bob_id) = await customer(app), await customer(app)
        await deliver(app, alice_id, await order(alice, ids["Mutton Biryani"]))
        await written(app)
        assert await recall(app, bob, "mutton biryani") == []

        await deliver(app, bob_id, await order(bob, ids["Gulab Jamun"]))
        await written(app)
        (only,) = await recall(app, bob, "mutton biryani")
        assert "Gulab Jamun" in only
        # The rows of others are closer to the question, and many. They must not push out Bob's.
        close = {"user_id": alice_id, "summary": "x", "embedding": meaning("mutton biryani")}
        await owner(insert(MemoryEmbedding).values([close] * 3000))
        await owner(text("ANALYZE memory_embeddings"))
        assert await recall(app, bob, "mutton biryani") == [only]

        # Purging is for one's own, too.
        assert (await bob.send("DELETE", "/me/memories"))[1] == {"forgotten": 1}
        assert len(await stored(alice_id)) == 3001

    with_app(monkeypatch, work)


def test_only_what_arrived_is_remembered_and_only_once(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(True, **DISHES)

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        memory = state(app).memory_service
        cancelled = await order(me, ids["Fish Curry"])
        assert (await me.send("POST", f"/orders/{cancelled}/cancel", {}))[0] == 200
        on_its_way = await order(me, ids["Fish Curry"])
        await deliver(app, user_id, on_its_way, steps=3)
        for order_id in (cancelled, on_its_way, uuid4()):
            memory.delivered(user_id, order_id)
        await written(app)
        assert await stored(user_id) == []

        await deliver(app, user_id, on_its_way, steps=1)
        await written(app)
        memory.delivered(user_id, on_its_way)
        await written(app)
        assert len(await stored(user_id)) == 1

    with_app(monkeypatch, work)


def test_what_is_purged_stays_away(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(True, **DISHES)
    asked, go_on = asyncio.Event(), asyncio.Event()

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        await deliver(app, user_id, await order(me, ids["Veg Momos"]))
        await written(app)
        embedder = state(app).memory_service.embedder
        embed = embedder.document

        async def slowly(words: str) -> Any:
            asked.set()
            await go_on.wait()
            return await embed(words)

        monkeypatch.setattr(embedder, "document", slowly)
        # One is being written, and one still waits, when the user wants to be forgotten.
        for name in ("Masala Dosa", "Fish Curry"):
            await deliver(app, user_id, await order(me, ids[name]))
        await asked.wait()
        assert (await me.send("DELETE", "/me/memories"))[1] == {"forgotten": 1}
        go_on.set()
        while not state(app).memory_service.queue.empty():
            await asyncio.sleep(0.02)
        # An order after the purge is a new start, and shows that the worker got this far.
        await deliver(app, user_id, await order(me, ids["Gulab Jamun"]))
        await written(app)
        (left,) = await recall(app, me, "dosa")
        assert "Gulab Jamun" in left
        assert (await me.send("DELETE", "/me/memories"))[1] == {"forgotten": 1}
        assert (await me.send("DELETE", "/me/memories"))[1] == {"forgotten": 0}
        # The orders themselves are still there.
        assert len((await me.send("GET", "/orders"))[1]["items"]) == 4

    with_app(monkeypatch, work)


def test_a_failing_model_costs_only_the_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(True, **DISHES)
    providers = FakeProviders()

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        providers.embedding_status = 503
        lost = await order(me, ids["Veg Momos"])
        await deliver(app, user_id, lost)
        assert (await me.send("GET", f"/orders/{lost}"))[1]["status"] == "DELIVERED"
        await written(app)
        assert len(providers.embedded) == 3
        assert await stored(user_id) == []

        providers.embedding_status = 200
        await deliver(app, user_id, await order(me, ids["Fish Curry"]))
        await written(app)
        assert len(await stored(user_id)) == 1
        providers.embedding_status = 429
        assert await recall(app, me, "a question that was not asked before") == []

    with_app(monkeypatch, work, providers=providers)


def test_the_days_limit_holds(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(True, **DISHES)
    providers = FakeProviders()

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        monkeypatch.setattr(state(app).memory_service, "daily_cap", 0)
        await deliver(app, user_id, await order(me, ids["Veg Momos"]))
        await written(app)
        assert (providers.embedded, await stored(user_id)) == ([], [])

    with_app(monkeypatch, work, providers=providers)


def test_who_may_ask_and_who_may_purge(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me, _ = await customer(app)
        token = bearer((await new_token(me))["token"])
        body = json.dumps({"text": "hi"}).encode()
        for headers, status in (
            ({"Authorization": token}, 403),
            ({"X-Proxy-Secret": SECRET}, 401),
            ({"Authorization": token, "X-Proxy-Secret": SECRET}, 200),
        ):
            given = headers | {"Content-Type": "application/json"}
            got, _, _ = await call(app, "POST", "/internal/agent/memories", given, body)
            assert got == status
        # A tool misled by a menu must not make Genie forget.
        assert (await Browser(app).send("DELETE", "/me/memories", Authorization=token))[0] == 403
        assert (await Browser(app).send("DELETE", "/me/memories"))[0] == 401
        assert (await me.send("DELETE", "/me/memories", X_CSRF_Token="wrong"))[0] == 403

    with_app(monkeypatch, work)
