"""Signing up, in and out through the real app."""

import pytest
from pydantic import SecretStr
from starlette.types import ASGIApp

from tests.browser import Browser, with_app
from tests.test_config import REQUIRED
from twiggy.transport.cookies import csrf_token

pytestmark = pytest.mark.usefixtures("app_login")

PASSWORD = "Mango-lassi-42"


def account(name: str) -> dict[str, str]:
    return {"email": f"{name}@x.in", "password": PASSWORD}


def test_signup_signs_in_and_logout_signs_out(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me = Browser(app)
        status, user = await me.send("POST", "/auth/signup", account("Flow"))
        assert status == 201
        assert user.keys() == {"id", "email", "created_at"}
        assert user["email"] == "flow@x.in"
        assert user["created_at"].endswith("Z")
        assert me.cookies.keys() == {"twg_session", "twg_csrf"}

        stolen = Browser(app)
        stolen.cookies = dict(me.cookies)
        assert await me.send("POST", "/auth/logout") == (204, None)
        assert me.cookies == {}

        status, error = await stolen.send("POST", "/auth/logout")
        assert (status, error["error"]["code"]) == (401, "AUTH_SESSION_EXPIRED")
        assert stolen.cookies == {}

    with_app(monkeypatch, work)


def test_login_and_its_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        assert (await Browser(app).send("POST", "/auth/signup", account("log")))[0] == 201
        status, user = await Browser(app).send("POST", "/auth/login", account("log"))
        assert (status, user["email"]) == (200, "log@x.in")

        wrong = account("log") | {"password": "Mango-lassi-43"}
        for body in (wrong, account("nobody")):
            me = Browser(app)
            status, error = await me.send("POST", "/auth/login", body)
            assert (status, error["error"]["code"]) == (401, "AUTH_INVALID_CREDENTIALS")
            assert error["error"]["details"] == {}
            assert me.cookies == {}

    with_app(monkeypatch, work)


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (account("taken"), (409, "AUTH_EMAIL_TAKEN")),
        (account("w1") | {"password": "Password1234!"}, (422, "AUTH_WEAK_PASSWORD")),
        (account("w2") | {"password": "short"}, (422, "AUTH_WEAK_PASSWORD")),
        (account("w3") | {"email": "nope"}, (422, "VALIDATION_EMAIL_INVALID")),
    ],
)
def test_signup_failures(
    monkeypatch: pytest.MonkeyPatch, body: dict[str, str], expected: tuple[int, str]
) -> None:
    async def work(app: ASGIApp) -> None:
        await Browser(app).send("POST", "/auth/signup", account("taken"))
        me = Browser(app)
        status, error = await me.send("POST", "/auth/signup", body)
        assert (status, error["error"]["code"]) == expected
        assert me.cookies == {}

    with_app(monkeypatch, work)


def test_signing_in_again_ends_the_session_this_browser_had(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def work(app: ASGIApp) -> None:
        me, other = Browser(app), Browser(app)
        await me.send("POST", "/auth/signup", account("again"))
        await other.send("POST", "/auth/login", account("again"))
        old = Browser(app)
        old.cookies = dict(me.cookies)

        wrong = account("again") | {"password": "Mango-lassi-43"}
        assert (await me.send("POST", "/auth/login", wrong))[0] == 401
        assert me.cookies == old.cookies

        assert (await me.send("POST", "/auth/login", account("again")))[0] == 200
        assert me.cookies["twg_session"] != old.cookies["twg_session"]
        assert (await old.send("POST", "/auth/logout"))[0] == 401
        assert (await other.send("POST", "/auth/logout"))[0] == 204
        assert (await me.send("POST", "/auth/logout"))[0] == 204

    with_app(monkeypatch, work)


def test_the_guard_covers_these_routes(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        for path in ("/auth/signup", "/auth/login"):
            status, error = await Browser(app).send(
                "POST", path, account("csrf"), Origin="https://evil.example"
            )
            assert (status, error["error"]["code"]) == (403, "AUTH_CSRF_MISMATCH")
        me = Browser(app)
        assert (await me.send("POST", "/auth/signup", account("csrf")))[0] == 201
        status, error = await me.send("POST", "/auth/logout", X_CSRF_Token="wrong")
        assert (status, error["error"]["code"]) == (403, "AUTH_CSRF_MISMATCH")
        assert (await me.send("POST", "/auth/logout"))[0] == 204

    with_app(monkeypatch, work)


def test_logout_needs_a_session_and_a_bearer_token_hides_the_cookie(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def work(app: ASGIApp) -> None:
        status, error = await Browser(app).send("POST", "/auth/logout")
        assert (status, error["error"]["code"]) == (401, "AUTH_TOKEN_MISSING")

        me = Browser(app)
        await me.send("POST", "/auth/signup", account("both"))
        for scheme in ("Bearer", "bearer", "BEARER"):
            status, error = await me.send("POST", "/auth/logout", Authorization=f"{scheme} twg_x")
            assert (status, error["error"]["code"]) == (401, "AUTH_TOKEN_INVALID")
        assert (await me.send("POST", "/auth/logout"))[0] == 204

    with_app(monkeypatch, work)


def test_redis_outage_is_a_502_that_keeps_the_cookies(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me = Browser(app)
        secret = SecretStr(REQUIRED["SESSION_SECRET"])
        me.cookies = {"twg_session": "mine"}
        me.cookies["twg_csrf"] = csrf_token(SecretStr("mine"), secret)
        status, error = await me.send("POST", "/auth/logout")
        assert (status, error["error"]["code"]) == (502, "UPSTREAM_REDIS_UNAVAILABLE")
        assert me.cookies["twg_session"] == "mine"

    # Nothing listens on port 1.
    with_app(monkeypatch, work, "redis://127.0.0.1:1/0")
