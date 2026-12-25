"""Reading, listing and cancelling orders, through the real app."""

import asyncio
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from starlette.types import ASGIApp

from tests.browser import Browser, with_app
from tests.test_cart_routes import menu
from tests.test_cart_service import owner
from tests.test_order_place import place, previewed
from tests.test_order_preview import HOME, customer, fill
from tests.test_token_routes import new_token

pytestmark = pytest.mark.usefixtures("app_login")


async def ordered(me: Browser, dish_id: str) -> str:
    await fill(me, dish_id)
    status, order = await place(me, await previewed(me))
    assert status == 201
    return str(order["id"])


async def set_status(order_id: str, status: str) -> None:
    await owner(text(f"UPDATE orders SET status = '{status}' WHERE id = '{order_id}'"))


def test_history_is_newest_first_in_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        status, empty = await me.send("GET", "/orders")
        assert (status, empty) == (200, {"items": [], "next_cursor": None, "page_size": 20})
        made = [await ordered(me, ids["idli"]) for _ in range(5)]
        # Two at the same moment: only their IDs can separate them.
        same = ", ".join(f"'{order_id}'" for order_id in made[1:4])
        await owner(
            text(f"UPDATE orders SET placed_at = '2026-01-01T00:00:00Z' WHERE id IN ({same})")
        )
        whole = [item["id"] for item in (await me.send("GET", "/orders"))[1]["items"]]
        assert whole[:2] == [made[4], made[0]]
        assert whole[2:] == sorted(made[1:4], reverse=True)

        for limit in (1, 2, 5):
            seen: list[str] = []
            cursor = ""
            while True:
                _, page = await me.send("GET", f"/orders?limit={limit}{cursor}")
                seen += [item["id"] for item in page["items"]]
                if page["next_cursor"] is None:
                    break
                cursor = f"&cursor={page['next_cursor']}"
            assert seen == whole

        await set_status(made[0], "DELIVERED")
        await set_status(made[1], "CANCELLED")
        _, some = await me.send("GET", "/orders?status=DELIVERED,CANCELLED")
        assert [item["id"] for item in some["items"]] == [made[0], made[1]]
        assert "delivery_address" not in some["items"][0]
        for bad in ("status=LOST", "cursor=nope", "limit=101"):
            assert (await me.send("GET", f"/orders?{bad}"))[0] == 422

    with_app(monkeypatch, work)


def test_only_the_owner_reaches_an_order(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, _ = await customer(app)
        other, _ = await customer(app)
        order_id = await ordered(me, ids["idli"])
        status, order = await me.send("GET", f"/orders/{order_id}")
        assert (status, order["delivery_address"]) == (200, HOME)
        assert (await other.send("GET", "/orders"))[1]["items"] == []
        answers = []
        for wanted in (order_id, uuid4()):
            for method, path in (("GET", ""), ("POST", "/cancel")):
                status, error = await other.send(method, f"/orders/{wanted}{path}")
                answers.append((status, error["error"]["code"], error["error"]["details"]))
        assert set(map(str, answers)) == {str((404, "ORDER_NOT_FOUND", {}))}
        assert (await Browser(app).send("GET", f"/orders/{order_id}"))[0] == 401
        status, error = await me.send("POST", f"/orders/{order_id}/cancel", X_CSRF_Token="no")
        assert (status, error["error"]["code"]) == (403, "AUTH_CSRF_MISMATCH")

        bearer = f"Bearer {(await new_token(me))['token']}"
        tool = Browser(app)
        path = f"/orders/{order_id}/cancel"
        assert (await tool.send("POST", path, Authorization=bearer))[0] == 200

    with_app(monkeypatch, work)


@pytest.mark.parametrize(
    ("status", "allowed"),
    [
        ("PLACED", True),
        ("ACCEPTED", True),
        ("PREPARING", False),
        ("OUT_FOR_DELIVERY", False),
        ("DELIVERED", False),
        ("CANCELLED", False),
    ],
)
def test_who_is_too_late_to_cancel(
    monkeypatch: pytest.MonkeyPatch, status: str, allowed: bool
) -> None:
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, _ = await customer(app)
        order_id = await ordered(me, ids["idli"])
        await set_status(order_id, status)
        before = (await me.send("GET", f"/orders/{order_id}"))[1]
        got, answer = await me.send(
            "POST", f"/orders/{order_id}/cancel", {"reason": "  changed my mind "}
        )
        after = (await me.send("GET", f"/orders/{order_id}"))[1]
        if allowed:
            assert (got, answer) == (200, after)
            assert (after["status"], after["cancel_reason"]) == ("CANCELLED", "changed my mind")
            assert after["timeline"][-1] == {
                "status": "CANCELLED",
                "at": after["cancelled_at"],
                "note": "changed my mind",
            }
        else:
            assert (got, answer["error"]["code"]) == (409, "ORDER_NOT_CANCELLABLE")
            assert answer["error"]["details"] == {"status": status}
            assert after == before

    with_app(monkeypatch, work)


def test_cancelling_twice_at_once_and_bad_reasons(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, _ = await customer(app)
        path = f"/orders/{UUID(await ordered(me, ids['idli']))}/cancel"
        for reason in ("a\0b", "x" * 201, 7):
            assert (await me.send("POST", path, {"reason": reason}))[0] == 422
        answers = await asyncio.gather(*(me.send("POST", path) for _ in range(4)))
        assert sorted(status for status, _ in answers) == [200, 409, 409, 409]
        (done,) = [answer for status, answer in answers if status == 200]
        assert [event["status"] for event in done["timeline"]] == ["PLACED", "CANCELLED"]
        assert done["cancel_reason"] is None

    with_app(monkeypatch, work)
