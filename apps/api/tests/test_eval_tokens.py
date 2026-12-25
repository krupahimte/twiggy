"""Throwaway users for automated tests."""

from uuid import UUID

import pytest
from starlette.types import ASGIApp

from tests.browser import Browser, with_app
from tests.test_config import REQUIRED

pytestmark = pytest.mark.usefixtures("app_login")

SECRET = REQUIRED["EVAL_SERVICE_SECRET"]
WISHES = {"diet": "jain", "allergens": ["peanut"], "city": "Pune", "budget_paise": 50000}


def test_token_belongs_to_a_new_user_who_is_ready_to_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def work(app: ASGIApp) -> None:
        runner = Browser(app)
        status, made = await runner.send("POST", "/eval/tokens", WISHES, X_Eval_Secret=SECRET)
        assert status == 201
        assert made.keys() == {"token", "user_id"}
        assert not runner.cookies
        status, user = await runner.send("GET", "/me", Authorization=f"Bearer {made['token']}")
        assert (status, user["id"]) == (200, str(UUID(made["user_id"])))
        profile = user["profile"]
        assert (profile["diet"], profile["allergens"]) == ("jain", ["peanut"])
        assert (profile["city"], profile["default_budget_paise"]) == ("Pune", 50000)
        assert profile["has_address"] is True
        again = (await runner.send("POST", "/eval/tokens", WISHES, X_Eval_Secret=SECRET))[1]
        assert again["user_id"] != made["user_id"]

    with_app(monkeypatch, work)


def test_only_with_the_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        runner = Browser(app)
        made = (await runner.send("POST", "/eval/tokens", WISHES, X_Eval_Secret=SECRET))[1]
        wrong: list[dict[str, str]] = [
            {},
            {"X_Eval_Secret": ""},
            {"X_Eval_Secret": SECRET[:-1]},
            {"X_Eval_Secret": "\u00e9"},
            {"Authorization": f"Bearer {made['token']}"},
        ]
        for headers in wrong:
            # Not even the body's mistakes are discussed.
            for body in (WISHES, {}):
                status, error = await runner.send("POST", "/eval/tokens", body, **headers)
                assert (status, error["error"]["code"]) == (403, "AUTH_NOT_PERMITTED")

    with_app(monkeypatch, work)
