"""Three people order together, through the real app: a host, a user and a guest."""

import asyncio
import base64
import json
from contextlib import suppress
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, update
from starlette.types import ASGIApp

from tests.browser import SITE, Browser, with_app
from tests.llm import FakeProviders, question, verdict
from tests.mcp_client import assistant
from tests.test_cart_routes import menu
from tests.test_cart_service import owner
from tests.test_guardrail_log import records
from tests.test_mcp_tools import refused as tool_refused
from tests.test_mcp_tools import use
from tests.test_order_place import orders_of, place, previewed
from tests.test_order_preview import customer, fill, rows
from tests.test_order_stream import watching
from tests.test_token_routes import new_token, signed_in
from twiggy.db.models import Dish, GroupCart, GroupParticipant, GuardrailLog, Order
from twiggy.domain.errors import RedisUnavailableError
from twiggy.domain.group import GroupNews
from twiggy.repositories.group_channel_repo import GroupChannelRepo
from twiggy.services import group_service
from twiggy.workers.group_sweeper import GroupSweeper

pytestmark = pytest.mark.usefixtures("app_login")


class Group:
    """A group and the browsers of those who are in it."""

    def __init__(self, app: ASGIApp, host: Browser, made: dict[str, Any]) -> None:
        self.app = app
        self.host = host
        self.id = made["id"]
        self.path = f"/groups/{made['id']}"
        self.token = made["share_url"].rpartition("/")[2]
        self.host_id = made["host_participant_id"]

    async def join(self, who: Browser | None = None, **form: Any) -> tuple[Browser, str]:
        who = who or Browser(self.app)
        status, joined = await who.send("POST", f"{self.path}/join", self.form(**form))
        assert status == 201, joined
        return who, joined["participant_id"]

    def form(self, **form: Any) -> dict[str, Any]:
        return {"share_token": self.token, "name": "Asha", "diet": "nonveg", "allergens": []} | form

    async def add(self, who: Browser, dish_id: str, quantity: int = 1, **more: Any) -> Any:
        body = {"dish_id": dish_id, "quantity": quantity} | more
        status, change = await who.send("POST", f"{self.path}/items", body)
        assert status == 201, change
        return change

    async def see(self, who: Browser | None = None) -> Any:
        status, group = await (who or self.host).send("GET", self.path)
        assert status == 200, group
        return group


async def started(app: ASGIApp, place_id: str, most: int = 10, **profile: Any) -> Group:
    host, _ = await customer(app, **profile)
    body = {"restaurant_id": place_id, "max_participants": most}
    status, made = await host.send("POST", "/groups", body)
    assert status == 201, made
    assert made["share_url"].startswith(f"{SITE}/join/")
    return Group(app, host, made)


async def error(who: Browser, method: str, path: str, body: object = None) -> tuple[int, str]:
    status, answer = await who.send(method, path, body)
    return status, answer["error"]["code"]


def test_a_group_that_cannot_start_leaves_a_record(monkeypatch: pytest.MonkeyPatch) -> None:
    closed, ids = menu(is_open=False, dosa={}), menu(dal={})

    async def work(app: ASGIApp) -> None:
        host, host_id = await customer(app)
        body = {"restaurant_id": closed["place"]}
        assert await error(host, "POST", "/groups", body) == (409, "CART_RESTAURANT_CLOSED")
        nobody, their_id = await signed_in(app, f"no-profile-{uuid4().hex}")
        body = {"restaurant_id": ids["place"]}
        assert await error(nobody, "POST", "/groups", body) == (403, "AUTH_PROFILE_REQUIRED")
        for user_id, code in (
            (host_id, "CART_RESTAURANT_CLOSED"),
            (their_id, "AUTH_PROFILE_REQUIRED"),
        ):
            (kept,) = await records(user_id)
            assert (kept["tool"], kept["payload"]["code"]) == ("start_group_order", code)

    with_app(monkeypatch, work)


def test_three_people_order_together(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(
        dal={"price_paise": 10000},
        kebab={"price_paise": 20000, "is_veg": False, "is_eggetarian": False},
        satay={"price_paise": 9000, "allergens": ["peanut"]},
        naan={"price_paise": 1000},
    )
    asked: list[Any] = []

    def critic(model: str, body: Any) -> tuple[int, str]:
        asked.append(question(body))
        return 200, verdict(body)

    async def work(app: ASGIApp) -> None:
        group = await started(app, ids["place"])
        friend, friend_user = await customer(app, diet="nonveg", allergens=["peanut"])
        _, friend_id = await group.join(friend, name="Ravi")
        guest, guest_id = await group.join(diet="veg")

        # Each is held to their own rules: the host and Ravi may eat this, the guest may not.
        await group.add(group.host, ids["kebab"])
        await group.add(friend, ids["kebab"])
        body = {"dish_id": ids["kebab"], "quantity": 1}
        assert await error(guest, "POST", f"{group.path}/items", body) == (422, "GUARDRAIL_DIET")
        body = {"dish_id": ids["satay"], "quantity": 1}
        assert (await error(friend, "POST", f"{group.path}/items", body))[0] == 422
        (blocked,) = await records(friend_user)
        assert (blocked["tool"], blocked["violation_type"]) == ("add_group_item", "allergen")

        await group.add(guest, ids["dal"], 2)
        change = await group.add(group.host, ids["naan"], 4, is_shared=True)
        own = {group.host_id: 20000, friend_id: 20000, guest_id: 20000}
        assert change["totals"] == {
            "totals_by_participant_paise": own,
            "shared_total_paise": 4000,
            "grand_total_paise": 64000,
        }
        shown = await group.see(guest)
        assert shown["my_participant_id"] == guest_id
        assert [one["name"] for one in shown["participants"]] == ["Host", "Ravi", "Asha"]
        assert len(shown["items"]) == 4

        host = group.host
        assert (await host.send("POST", f"{group.path}/close"))[1]["status"] == "closed"
        assert await error(guest, "POST", f"{group.path}/items", body) == (410, "GROUP_CLOSED")
        status, preview = await host.send("POST", f"{group.path}/preview")
        assert (status, preview["total_paise"]) == (201, 64000)
        # Ravi and the host's kebabs are two lines, as they belong to two people.
        assert len(preview["items"]) == 4

        # A profile that changes meanwhile counts, as for a solo order.
        order = {"confirmation_id": preview["confirmation_id"]}
        key = uuid4().hex
        first = await host.send("POST", f"{group.path}/place", order, X_Idempotency_Key=key)
        again = await host.send("POST", f"{group.path}/place", order, X_Idempotency_Key=key)
        assert first == again
        status, placed = first
        assert (status, placed["source"], placed["total_paise"]) == (201, "group", 64000)

        (row,) = await rows(select(Order.__table__).where(Order.id == UUID(placed["id"])))
        assert str(row.group_id) == group.id
        parts = {one["name"]: one for one in row.group_metadata["participants"]}
        # 4000 for three: one paisa is left over, and the host pays it.
        assert {name: one["shared_part_paise"] for name, one in parts.items()} == {
            "Host": 1334,
            "Ravi": 1333,
            "Asha": 1333,
        }
        assert sum(o["own_total_paise"] + o["shared_part_paise"] for o in parts.values()) == 64000
        assert parts["Asha"]["items"][0]["dish_name"] == "dal"
        assert (await group.see())["status"] == "ordered"
        assert await orders_of(friend_user) == 0

        # The critic read everyone's dishes with their rules. The host has none to break.
        assert sorted(sorted(dish["name"] for dish in one["dishes"]) for one in asked) == [
            ["dal", "naan"],
            ["kebab", "naan"],
        ]

    with_app(monkeypatch, work, providers=FakeProviders(critic))


def test_a_shared_dish_has_to_suit_everyone(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(dal={}, satay={"allergens": ["peanut"]}, egg={"is_veg": False})

    async def work(app: ASGIApp) -> None:
        group = await started(app, ids["place"])
        shy, shy_id = await group.join(
            name="Meera", diet="eggetarian", allergens=["peanut"], share_allergens_with_host=False
        )
        path = f"{group.path}/items"

        async def share(dish: str) -> Any:
            body = {"dish_id": ids[dish], "quantity": 1, "is_shared": True}
            status, answer = await group.host.send("POST", path, body)
            assert status == 422
            return answer["error"]

        blocked = await share("satay")
        # Whose rule it is, but not what they are allergic to: Meera did not want to tell.
        assert blocked["code"] == "GUARDRAIL_ALLERGEN"
        assert blocked["details"] == {
            "dish_id": ids["satay"],
            "participant_id": shy_id,
            "participant_name": "Meera",
            "reason": "private",
        }
        assert "peanut" not in json.dumps(blocked)
        assert (await group.see())["participants"][1]["allergens"] is None
        # Those who agreed told the host, and not the other guests.
        await group.join(name="Om", allergens=["soy"])
        assert (await group.see())["participants"][2]["allergens"] == ["soy"]
        assert (await group.see(shy))["participants"][2]["allergens"] is None
        assert (await group.see(shy))["participants"][0]["allergens"] is None
        assert (await group.see(shy))["participants"][1]["allergens"] == ["peanut"]

        _, veg_id = await group.join(name="Dev", diet="veg")
        blocked = await share("egg")
        assert (blocked["code"], blocked["details"]["participant_id"]) == ("GUARDRAIL_DIET", veg_id)
        logged = await rows(select(GuardrailLog.violation_type, GuardrailLog.payload))
        ours = [row for row in logged if veg_id in str(row.payload) or shy_id in str(row.payload)]
        assert {row.violation_type for row in ours} == {"group_participant"}
        assert "Meera" not in str(ours)

        # Sharing a dish later is the same question.
        mine = (await group.add(group.host, ids["egg"]))["item"]["id"]
        change = {"is_shared": True}
        assert (await error(group.host, "PATCH", f"{path}/{mine}", change))[1] == "GUARDRAIL_DIET"

        # Someone who joins later is protected when the order is previewed.
        assert (await group.host.send("DELETE", f"{path}/{mine}"))[0] == 204
        await group.add(group.host, ids["dal"], is_shared=True)
        await owner(update(Dish).where(Dish.id == UUID(ids["dal"])).values(allergens=["peanut"]))
        assert (await error(group.host, "POST", f"{group.path}/preview"))[1] == "GUARDRAIL_ALLERGEN"

    with_app(monkeypatch, work)


def test_the_host_cannot_change_what_a_guest_may_eat(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(dal={})

    async def work(app: ASGIApp) -> None:
        group = await started(app, ids["place"])
        guest, _ = await group.join(diet="veg")
        item = (await group.add(guest, ids["dal"]))["item"]
        path = f"{group.path}/items/{item['id']}"
        status, change = await group.host.send("PATCH", path, {"quantity": 3})
        assert (status, change["item"]["quantity"]) == (200, 3)
        await owner(update(Dish).where(Dish.id == UUID(ids["dal"])).values(is_veg=False))
        status, answer = await group.host.send("PATCH", path, {"quantity": 4})
        assert (status, answer["error"]["code"]) == (422, "GUARDRAIL_DIET")
        assert answer["error"]["details"]["participant_name"] == "Asha"
        # After closing, the host can still take it out, or nobody would get anything.
        await group.host.send("POST", f"{group.path}/close")
        assert await error(guest, "DELETE", path) == (410, "GROUP_CLOSED")
        assert (await group.host.send("DELETE", path))[0] == 204
        assert (await error(group.host, "POST", f"{group.path}/preview"))[1] == "CART_EMPTY"

    with_app(monkeypatch, work)


def test_what_only_the_host_may_do(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(dal={})

    async def work(app: ASGIApp) -> None:
        group = await started(app, ids["place"])
        friend, _ = await customer(app)
        await group.join(friend)
        guest, _ = await group.join()
        theirs = (await group.add(group.host, ids["dal"]))["item"]["id"]
        preview = (await group.host.send("POST", f"{group.path}/preview"))[1]["confirmation_id"]
        shared = {"dish_id": ids["dal"], "quantity": 1, "is_shared": True}
        for who in (friend, guest):
            mine = (await group.add(who, ids["dal"]))["item"]["id"]
            for method, path, body in (
                ("POST", "/close", None),
                ("POST", "/revoke-link", None),
                ("POST", "/items", shared),
                ("PATCH", f"/items/{mine}", {"is_shared": True}),
                ("PATCH", f"/items/{theirs}", {"quantity": 9}),
                ("DELETE", f"/items/{theirs}", None),
            ):
                assert await error(who, method, group.path + path, body) == (403, "GROUP_NOT_HOST")
        assert await error(friend, "POST", f"{group.path}/preview") == (403, "GROUP_NOT_HOST")
        assert await error(guest, "POST", f"{group.path}/preview") == (401, "AUTH_TOKEN_MISSING")
        order = {"confirmation_id": preview}
        for who, wanted in ((friend, 403), (guest, 401)):
            status, _ = await who.send(
                "POST", f"{group.path}/place", order, X_Idempotency_Key=uuid4().hex
            )
            assert status == wanted
        stranger, _ = await customer(app)
        for method, path in (("GET", ""), ("POST", "/close"), ("POST", "/preview")):
            assert (await error(stranger, method, group.path + path))[0] == 404
        assert (await group.see())["status"] == "open"

    with_app(monkeypatch, work)


def test_a_guest_reaches_nothing_else(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(dal={})

    async def work(app: ASGIApp) -> None:
        group = await started(app, ids["place"])
        other = await started(app, ids["place"])
        guest, guest_id = await group.join()
        cookie = guest.headers["set-cookie"]
        assert "HttpOnly" in cookie and "SameSite=lax" in cookie
        assert "Asha" not in cookie and "Asha" not in str(base64.b64decode(cookie[52:200] + "=="))
        assert (await guest.send("GET", f"{group.path}/menu"))[1]["items"][0]["name"] == "dal"

        for method, path in (
            ("GET", "/me"),
            ("GET", "/cart"),
            ("POST", "/cart/items"),
            ("GET", "/orders"),
            ("POST", "/orders/preview"),
            ("GET", "/tokens"),
            ("GET", "/restaurants"),
            ("GET", f"/restaurants/{ids['place']}/menu"),
            ("POST", "/groups"),
            ("GET", other.path),
        ):
            assert (await error(guest, method, path, None if method == "GET" else {}))[0] == 401

        # The same cookie under another group's name, or for someone else, is worth nothing.
        name = f"twg_guest_{group.id}"
        value = guest.cookies[name]
        body, _, signature = value.partition(".")
        thief = Browser(app)
        thief.cookies = {f"twg_guest_{other.id}": value}
        assert (await error(thief, "GET", other.path))[0] == 401
        forged = json.loads(base64.urlsafe_b64decode(body + "=="))
        forged["participant_id"] = group.host_id
        fake = base64.urlsafe_b64encode(json.dumps(forged).encode()).decode().rstrip("=")
        for bad in (f"{fake}.{signature}", f"{body}.", body, "x.y", "."):
            thief.cookies = {name: bad}
            assert (await error(thief, "GET", group.path))[0] == 401

        # Another website cannot act for the guest.
        item = {"dish_id": ids["dal"], "quantity": 1}
        status, _ = await guest.send("POST", f"{group.path}/items", item, Origin="https://evil.x")
        assert status == 403

        # The cookie only names someone. Whether they are in the group is looked up.
        await owner(
            update(GroupParticipant)
            .where(GroupParticipant.id == UUID(guest_id))
            .values(left_at=func.now())
        )
        assert (await error(guest, "GET", group.path))[0] == 404

    with_app(monkeypatch, work)


def test_joining(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(dal={"allergens": ["dairy"]}, kebab={"is_veg": False})

    async def work(app: ASGIApp) -> None:
        group = await started(app, ids["place"], most=3)
        look = f"/groups/by-token/{group.token}"
        status, seen = await Browser(app).send("GET", look)
        assert (status, seen["group_id"], seen["participants_count"]) == (200, group.id, 1)
        assert seen["restaurant_summary"]["name"] == "Here"
        assert "@" not in json.dumps(seen)

        # Signed in, the profile counts. The form can add an allergy but not take a rule away.
        friend, _ = await customer(app, diet="veg", allergens=["dairy"])
        _, friend_id = await group.join(friend, allergens=["peanut"], name=None)
        assert not [name for name in friend.cookies if name.startswith("twg_guest")]
        me = (await group.see(friend))["participants"][1]
        assert (me["diet"], me["allergens"]) == ("veg", ["dairy", "peanut"])
        assert (await group.see())["participants"][1]["allergens"] == ["dairy", "peanut"]
        assert me["name"] == "Friend 2"
        assert (await group.join(friend))[1] == friend_id

        # A changed profile counts at once.
        await friend.send("PATCH", "/me/profile", {"allergens": [], "diet": "nonveg"})
        await group.add(friend, ids["kebab"])

        join = f"{group.path}/join"
        nameless = group.form(name=None)
        assert await error(Browser(app), "POST", join, nameless) == (
            400,
            "VALIDATION_FIELD_REQUIRED",
        )
        answers = await asyncio.gather(
            *(Browser(app).send("POST", join, group.form()) for _ in range(5))
        )
        assert sorted(status for status, _ in answers) == [201, 409, 409, 409, 409]
        codes = {answer["error"]["code"] for status, answer in answers if status == 409}
        assert codes == {"GROUP_FULL"}

        # The link of one group does not open another.
        other = await started(app, ids["place"])
        wrong = other.form(share_token=group.token)
        assert await error(Browser(app), "POST", f"{other.path}/join", wrong) == (
            404,
            "GROUP_SHARE_TOKEN_INVALID",
        )

        (kept,) = await rows(
            select(GroupCart.share_token_hash).where(GroupCart.id == UUID(group.id))
        )
        assert group.token not in kept.share_token_hash
        assert (await group.host.send("POST", f"{group.path}/revoke-link"))[0] == 204
        assert await error(Browser(app), "GET", look) == (404, "GROUP_SHARE_TOKEN_INVALID")
        assert (await error(Browser(app), "POST", join, group.form()))[0] == 404
        assert (await friend.send("GET", group.path))[0] == 200

    with_app(monkeypatch, work)


def test_time_runs_out(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(dal={})

    async def work(app: ASGIApp) -> None:
        group = await started(app, ids["place"])
        guest, _ = await group.join()
        await group.add(guest, ids["dal"])
        over = func.now() - timedelta(seconds=1)
        ours = GroupCart.id == UUID(group.id)
        await owner(update(GroupCart).where(ours).values(expires_at=over))
        # Before the sweeper came round, and after.
        for _ in range(2):
            assert (await group.see(guest))["status"] == "expired"
            for who, method, path, body in (
                (guest, "POST", f"{group.path}/items", {"dish_id": ids["dal"], "quantity": 1}),
                (group.host, "POST", f"{group.path}/close", None),
                (group.host, "POST", f"{group.path}/preview", None),
                (Browser(app), "GET", f"/groups/by-token/{group.token}", None),
                (Browser(app), "POST", f"{group.path}/join", group.form()),
            ):
                assert await error(who, method, path, body) == (410, "GROUP_EXPIRED")
            sweeper = GroupSweeper(app.app.state.group_service)  # type: ignore[attr-defined]
            with suppress(TimeoutError):
                await asyncio.wait_for(sweeper.run(), 0.5)
        (row,) = await rows(select(GroupCart.status).where(GroupCart.id == UUID(group.id)))
        assert row.status == "expired"
        async with watching(guest, group.id, "groups") as stream:
            assert stream.status == 204

    with_app(monkeypatch, work)


def test_an_order_announced_late_is_still_heard(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(dal={})
    monkeypatch.setattr(group_service, "KEEP_ALIVE", timedelta(seconds=0.1))
    publish = GroupChannelRepo.publish

    async def late(self: GroupChannelRepo, group_id: UUID, news: GroupNews) -> None:
        if news.event == "order_placed":
            # The group is over by now, and the stream looks at it several times meanwhile.
            await asyncio.sleep(0.7)
        await publish(self, group_id, news)

    monkeypatch.setattr(GroupChannelRepo, "publish", late)

    async def work(app: ASGIApp) -> None:
        group = await started(app, ids["place"])
        guest, _ = await group.join()
        await group.add(guest, ids["dal"])
        async with watching(guest, group.id, "groups") as stream:
            await group.host.send("POST", f"{group.path}/close")
            shown = (await group.host.send("POST", f"{group.path}/preview"))[1]
            order = {"confirmation_id": shown["confirmation_id"]}
            await group.host.send("POST", f"{group.path}/place", order, X_Idempotency_Key="a" * 32)
            heard = [event["event"] for event in await stream.rest() if "event" in event]
        assert heard == ["cart_closed", "order_placed"]

    with_app(monkeypatch, work)


def test_everyone_hears_what_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(dal={}, naan={})
    monkeypatch.setattr(group_service, "KEEP_ALIVE", timedelta(seconds=0.2))

    async def work(app: ASGIApp) -> None:
        group = await started(app, ids["place"])
        guest, _ = await group.join()

        async def heard(stream: Any) -> tuple[str, Any]:
            while True:
                found = await stream.next()
                assert found is not None
                if "event" in found:
                    return found["event"], json.loads(found["data"])

        async with (
            watching(guest, group.id, "groups") as one,
            watching(group.host, group.id, "groups") as two,
        ):
            assert (one.status, two.status) == (200, 200)
            _, late_id = await group.join(allergens=["soy"], share_allergens_with_host=False)
            item = (await group.add(guest, ids["dal"]))["item"]
            path = f"{group.path}/items/{item['id']}"
            await guest.send("PATCH", path, {"quantity": 2})
            await guest.send("DELETE", path)
            await group.add(group.host, ids["naan"])
            await group.host.send("POST", f"{group.path}/close")
            shown = (await group.host.send("POST", f"{group.path}/preview"))[1]
            order = {"confirmation_id": shown["confirmation_id"]}
            await group.host.send("POST", f"{group.path}/place", order, X_Idempotency_Key="a" * 32)
            for stream in (one, two):
                names, data = zip(*[await heard(stream) for _ in range(7)], strict=True)
                assert names == (
                    "participant_joined",
                    "item_added",
                    "item_updated",
                    "item_removed",
                    "item_added",
                    "cart_closed",
                    "order_placed",
                )
                assert data[0]["participant"]["id"] == late_id
                assert data[0]["participant"]["allergens"] is None
                assert data[2]["item"]["quantity"] == 2
                assert data[3]["totals"]["grand_total_paise"] == 0
                # Nothing can happen any more, so the connection ends.
                assert await stream.rest() == []
        stranger, _ = await customer(app)
        async with watching(stranger, group.id, "groups") as stream:
            assert stream.status == 404
        async with watching(Browser(app), group.id, "groups") as stream:
            assert stream.status == 401

    with_app(monkeypatch, work)


def test_changes_stand_without_live_updates(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(dal={})

    async def broken(*_: object) -> None:
        raise RedisUnavailableError

    async def work(app: ASGIApp) -> None:
        group = await started(app, ids["place"])
        monkeypatch.setattr(GroupChannelRepo, "publish", broken)
        await group.add(group.host, ids["dal"])
        assert len((await group.see())["items"]) == 1

    with_app(monkeypatch, work)


def test_previews_do_not_mix(monkeypatch: pytest.MonkeyPatch) -> None:
    """A yes to one order is not a yes to another."""
    ids = menu(dal={}, naan={})

    async def work(app: ASGIApp) -> None:
        group = await started(app, ids["place"])
        host = group.host
        await group.add(host, ids["dal"])
        await fill(host, ids["naan"])
        solo = await previewed(host)
        ours = (await host.send("POST", f"{group.path}/preview"))[1]["confirmation_id"]
        assert solo != ours
        status, answer = await place(host, ours)
        assert (status, answer["error"]["code"]) == (422, "CONFIRMATION_SCOPE_MISMATCH")
        status, answer = await host.send(
            "POST", f"{group.path}/place", {"confirmation_id": solo}, X_Idempotency_Key="b" * 32
        )
        assert (status, answer["error"]["code"]) == (422, "CONFIRMATION_SCOPE_MISMATCH")
        # Both are still good for what they were given for, and ordering one leaves the other.
        assert (await place(host, solo))[0] == 201
        assert (await group.see())["status"] == "open"

        # The group's preview ends when anyone changes anything.
        guest, _ = await group.join()
        await group.add(guest, ids["dal"])
        status, answer = await host.send(
            "POST", f"{group.path}/place", {"confirmation_id": ours}, X_Idempotency_Key="c" * 32
        )
        assert (status, answer["error"]["code"]) == (422, "CONFIRMATION_INVALID")

    with_app(monkeypatch, work)


def test_the_critic_reads_for_each_person(monkeypatch: pytest.MonkeyPatch) -> None:
    # Nobody recorded the peanuts.
    ids = menu(chikki={}, dal={})

    def critic(model: str, body: Any) -> tuple[int, str]:
        rules = question(body)["rules"]["must_not_contain"]
        return 200, verdict(body, chikki=["peanut"] if "peanut" in rules else [])

    async def work(app: ASGIApp) -> None:
        group = await started(app, ids["place"])
        guest, guest_id = await group.join(allergens=["peanut"], share_allergens_with_host=True)
        await group.add(group.host, ids["chikki"])
        await group.add(guest, ids["dal"])

        async def order() -> tuple[int, Any]:
            shown = (await group.host.send("POST", f"{group.path}/preview"))[1]
            body = {"confirmation_id": shown["confirmation_id"]}
            path = f"{group.path}/place"
            return await group.host.send("POST", path, body, X_Idempotency_Key=uuid4().hex)

        await group.add(guest, ids["chikki"])
        status, answer = await order()
        assert (status, answer["error"]["code"]) == (422, "GUARDRAIL_ALLERGEN")
        details = answer["error"]["details"]
        assert (details["participant_id"], details["allergens"]) == (guest_id, ["peanut"])
        assert details["dish_id"] == ids["chikki"]
        items = (await group.see(guest))["items"]
        (mine,) = [
            one["id"]
            for one in items
            if (one["participant_id"], one["dish_id"]) == (guest_id, ids["chikki"])
        ]
        assert (await guest.send("DELETE", f"{group.path}/items/{mine}"))[0] == 204
        # The host's own chikki is fine: the host has no rule against it.
        assert (await order())[0] == 201

    with_app(monkeypatch, work, providers=FakeProviders(critic))


def test_assistants_can_do_the_same(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = menu(dal={"price_paise": 5000})

    async def work(app: ASGIApp) -> None:
        me, user_id = await customer(app)
        async with assistant(app, (await new_token(me))["token"]) as ai:
            made = await use(ai, "start_group_order", restaurant_id=ids["place"])
            group = Group(app, me, made)
            mine = {"group_id": group.id}
            guest, _ = await group.join(diet="veg")
            theirs = (await group.add(guest, ids["dal"]))["item"]["id"]
            await use(ai, "add_group_item", **mine, dish_id=ids["dal"], quantity=1)
            await use(ai, "update_group_item", **mine, item_id=theirs, quantity=2)
            assert (await use(ai, "view_group_order", **mine))["grand_total_paise"] == 15000
            left = await use(ai, "remove_group_item", **mine, item_id=theirs)
            assert left["grand_total_paise"] == 5000
            assert (await use(ai, "close_group_order", **mine))["status"] == "closed"
            shown = await use(ai, "preview_group_order", **mine)
            yes = {"confirmation_id": shown["confirmation_id"]}
            placed = await use(ai, "place_group_order", **mine, **yes)
            assert "delivery_address" not in placed
            assert (await use(ai, "place_group_order", **mine, **yes))["id"] == placed["id"]
        assert await orders_of(user_id) == 1

    with_app(monkeypatch, work)


def test_switched_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROUPS_ENABLED", "false")
    ids = menu(dal={})

    async def work(app: ASGIApp) -> None:
        me, _ = await customer(app)
        assert (await me.send("POST", "/groups", {"restaurant_id": ids["place"]}))[0] == 404
        async with watching(me, uuid4(), "groups") as stream:
            assert stream.status == 404
        async with assistant(app, (await new_token(me))["token"]) as ai:
            assert not [one for one in (await ai.list_tools()).tools if "group" in one.name]
            with pytest.raises(Exception, match="no tool with this name"):
                await tool_refused(ai, "start_group_order", restaurant_id=ids["place"])

    with_app(monkeypatch, work)
