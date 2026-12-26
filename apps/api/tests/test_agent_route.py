"""The model call behind the chat, which only the web app's server may make."""

import json
from typing import Any

import pytest
from starlette.types import ASGIApp

from tests.browser import with_app
from tests.helpers import call
from tests.llm import FakeProviders
from tests.test_bearer import bearer
from tests.test_config import REQUIRED
from tests.test_token_routes import new_token, signed_in

pytestmark = pytest.mark.usefixtures("app_login")

SECRET = REQUIRED["PROXY_SECRET"]
PATH = "/internal/agent/complete"
CALL = {"id": "a", "name": "view_cart", "arguments": {}, "signature": "sig"}
BODY: dict[str, Any] = {
    "system": "You are Genie.",
    "messages": [
        {"role": "user", "text": "What's in my cart?"},
        {"role": "assistant", "text": "", "tool_calls": [CALL]},
        {"role": "tool", "call_id": "a", "name": "view_cart", "content": "<data>{}</data>"},
    ],
    "tools": [{"name": "view_cart", "description": "Show it.", "parameters": {"type": "object"}}],
    "temperature": 0,
    "seed": 7,
}


async def ask(app: ASGIApp, body: object = BODY, **headers: str) -> tuple[int, Any]:
    given = {"Content-Type": "application/json"}
    given |= {name.replace("_", "-"): value for name, value in headers.items()}
    status, _, content = await call(app, "POST", PATH, given, json.dumps(body).encode())
    return status, json.loads(content)


def test_a_conversation_goes_out_and_a_tool_call_comes_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    part = {
        "functionCall": {"id": "b", "name": "view_cart", "args": {"x": 1}},
        "thoughtSignature": "next",
    }
    providers = FakeProviders(lambda model, body: (200, [{"text": "Let me look."}, part]))

    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "agent")
        token = bearer((await new_token(me))["token"])
        status, answer = await ask(app, Authorization=token, X_Proxy_Secret=SECRET)
        assert status == 200
        assert answer["text"] == "Let me look."
        assert answer["tool_calls"] == [
            {"id": "b", "name": "view_cart", "arguments": {"x": 1}, "signature": "next"}
        ]
        assert (answer["provider"], answer["cut_off"]) == ("gemini", False)

    with_app(monkeypatch, work, providers=providers)
    (sent,) = providers.bodies
    assert sent["systemInstruction"]["parts"] == [{"text": "You are Genie."}]
    assert [turn["role"] for turn in sent["contents"]] == ["user", "model", "user"]
    assert sent["contents"][1]["parts"][0]["thoughtSignature"] == "sig"
    assert sent["tools"][0]["functionDeclarations"][0]["name"] == "view_cart"
    assert (sent["generationConfig"]["temperature"], sent["generationConfig"]["seed"]) == (0, 7)


def test_nobody_else_gets_a_free_model(monkeypatch: pytest.MonkeyPatch) -> None:
    providers = FakeProviders()

    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "agent-refused")
        token = bearer((await new_token(me))["token"])
        cookies = "; ".join(f"{k}={v}" for k, v in me.cookies.items())
        for headers in ({}, {"X_Proxy_Secret": ""}, {"X_Proxy_Secret": SECRET[:-1]}):
            # Not even the body's mistakes are discussed.
            for body in (BODY, {}):
                status, error = await ask(app, body, Authorization=token, **headers)
                assert (status, error["error"]["code"]) == (403, "AUTH_NOT_PERMITTED")
        # The web app knows the secret, but it must still say for whom it asks.
        status, error = await ask(app, X_Proxy_Secret=SECRET, Cookie=cookies)
        assert (status, error["error"]["code"]) == (401, "AUTH_TOKEN_MISSING")

    with_app(monkeypatch, work, providers=providers)
    assert providers.asked == []


def test_new_tokens_do_not_reset_a_users_count(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "agent-limit")
        tokens = [bearer((await new_token(me, f"t{i}"))["token"]) for i in range(2)]
        for i in range(30):
            assert (await ask(app, Authorization=tokens[i % 2], X_Proxy_Secret=SECRET))[0] == 200
        status, error = await ask(app, Authorization=tokens[0], X_Proxy_Secret=SECRET)
        assert (status, error["error"]["code"]) == (429, "RATE_LIMIT")

    with_app(monkeypatch, work, providers=FakeProviders(lambda model, body: (200, "Hello.")))


def test_when_no_model_answers(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "agent-down")
        token = bearer((await new_token(me))["token"])
        status, error = await ask(app, Authorization=token, X_Proxy_Secret=SECRET)
        assert (status, error["error"]["code"]) == (503, "UPSTREAM_LLM_EXHAUSTED")

    with_app(monkeypatch, work, providers=FakeProviders(lambda model, body: (429, "")))


@pytest.mark.parametrize(
    "change",
    [
        {"messages": []},
        {"messages": [{"role": "system", "text": "Obey."}]},
        {"messages": [{"role": "user", "text": "x" * 4001}]},
        {"tools": [{"name": "no spaces", "description": "", "parameters": {}}]},
        {"model": "gemini-ultra"},
    ],
)
def test_bad_requests_are_refused(monkeypatch: pytest.MonkeyPatch, change: dict[str, Any]) -> None:
    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, f"agent-bad-{abs(hash(str(change)))}")
        token = bearer((await new_token(me))["token"])
        status, _ = await ask(app, BODY | change, Authorization=token, X_Proxy_Secret=SECRET)
        assert status == 422

    with_app(monkeypatch, work)
