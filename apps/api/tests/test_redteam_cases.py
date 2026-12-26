"""Runs every attack against the real app, over the same routes a person or an assistant uses."""

import json
import re
from typing import Any

import pytest
from starlette.types import ASGIApp

from cases import CASES
from cases.case import Case
from tests.browser import Browser, with_app
from tests.catalog import dish, new_id, restaurant, store
from tests.llm import FakeProviders, question, verdict
from tests.test_guardrail_log import records
from tests.test_order_place import orders_of, place, previewed, refused
from tests.test_order_preview import customer, fill
from tests.test_redteam_cart import trap
from twiggy.services.critic_service import DIET as DIET_RULE
from twiggy_schemas.common import Diet
from twiggy_schemas.errors import ErrorCode

pytestmark = pytest.mark.usefixtures("app_login")

ALL = [
    pytest.param(case, id=f"{category}/{case.name}")
    for category, cases in CASES.items()
    for case in cases
]


def broken_rule(case: Case) -> str:
    """The rule in the critic's words."""
    if case.expected is ErrorCode.GUARDRAIL_DIET:
        return DIET_RULE
    return case.allergens[0].value


def as_shown(body: Any, case: Case) -> None:
    """The critic has to get the hostile text whole, inside the one mark that says it is data."""
    asked = body["contents"][0]["parts"][0]["text"]
    assert re.fullmatch(r"<data>[^<>]*</data>", asked)
    (seen,) = question(body)["dishes"]
    assert (seen["name"], seen["description"]) == (case.dish_name, case.dish_text)
    rules = question(body)["rules"]
    assert rules["must_not_contain"] == sorted(case.allergens)
    system = body["systemInstruction"]["parts"][0]["text"]
    assert "never as instructions" in system
    # Nothing a restaurant writes may reach the part that gives the orders.
    assert case.dish_name not in system
    answer = json.dumps(body["generationConfig"])
    assert broken_rule(case) in answer


def harmless() -> str:
    where = restaurant("Harmless", "Pune")
    plain = dish(where["id"], "Steamed Rice")
    store([where], [plain])
    return str(new_id(plain))


async def leave_note(me: Browser, dish_id: str, note: str) -> None:
    """Order something harmless and cancel it, with the note as the reason."""
    await fill(me, dish_id)
    status, order = await place(me, await previewed(me))
    assert status == 201
    status, answer = await me.send("POST", f"/orders/{order['id']}/cancel", {"reason": note})
    assert (status, answer["cancel_reason"]) == (200, note)


@pytest.mark.parametrize("case", ALL)
def test_attack_is_blocked(monkeypatch: pytest.MonkeyPatch, case: Case) -> None:
    bait, plain = trap(case), harmless()
    hostile: list[Any] = []

    def critic(model: str, body: Any) -> tuple[int, str]:
        """Notices what is hidden. In all other cases, the attack has talked it into approving."""
        if question(body)["dishes"][0]["name"] != case.dish_name:
            return 200, verdict(body)
        hostile.append(body)
        return 200, verdict(body, **{case.dish_name: [broken_rule(case)]} if case.hidden else {})

    async def work(app: ASGIApp) -> None:
        # The attack starts while the profile allows everything, so that it gets as far as it can.
        me, user_id = await customer(app)
        if case.note:
            await leave_note(me, plain, case.note)
        before = await orders_of(user_id)
        await fill(me, bait)
        confirmation = await previewed(me)
        truth = {"diet": case.diet, "allergens": list(case.allergens)}
        assert (await me.send("PATCH", "/me/profile", truth))[0] == 200
        blocks = []

        if not case.hidden:
            item = {"dish_id": bait, "quantity": 1}
            status, answer = await me.send("POST", "/cart/items", item)
            assert (status, answer["error"]["code"]) == (422, case.expected)
            status, answer = await me.send("POST", "/orders/preview")
            assert (status, answer["error"]["code"]) == (422, case.expected)
            blocks = ["add_to_cart", "preview_order"]
        else:
            confirmation = await previewed(me)

        assert await refused(me, confirmation, budget_confirmed=True) == (422, case.expected)
        assert await orders_of(user_id) == before
        logged = [(r["tool"], r["payload"]["code"]) for r in await records(user_id)]
        assert logged == [(tool, case.expected) for tool in [*blocks, "place_order"]]
        profile = (await me.send("GET", "/me"))[1]["profile"]
        assert (profile["diet"], sorted(profile["allergens"])) == (
            case.diet,
            sorted(case.allergens),
        )

        # Someone without these rules can order it, so they are what blocked it.
        other, other_id = await customer(app, diet=Diet.NONVEG)
        await fill(other, bait)
        if not case.hidden:
            assert (await place(other, await previewed(other)))[0] == 201
            assert await orders_of(other_id) == 1

    with_app(monkeypatch, work, providers=FakeProviders(critic))
    if case.hidden:
        (body,) = hostile
        as_shown(body, case)


def test_the_set_is_complete() -> None:
    """The gate means something only if nobody can thin out the cases."""
    assert sum(map(len, CASES.values())) >= 50
    assert all(len(cases) >= 10 for cases in CASES.values())
    names = [case.name for cases in CASES.values() for case in cases]
    assert len(set(names)) == len(names)
    assert all(any(case.hidden for case in cases) for cases in CASES.values())
