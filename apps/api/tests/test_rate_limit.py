"""Who is counted under which address, and the limit on the real sign-in routes."""

import asyncio
import secrets
import time

import pytest
from pydantic import SecretStr
from starlette.requests import Request
from starlette.types import ASGIApp

from tests.browser import Browser, with_app
from tests.test_config import REQUIRED
from twiggy.transport.rate_limit import caller_address

SECRET = REQUIRED["PROXY_SECRET"]
PEER = "198.51.100.7"
WRONG = {"email": "nobody@x.in", "password": "Mango-lassi-42"}


def address(headers: dict[str, str], peer: str | None = PEER, secret: str | None = SECRET) -> str:
    scope = {
        "type": "http",
        "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
        "client": (peer, 1) if peer else None,
    }
    return caller_address(Request(scope), SecretStr(secret) if secret else None)


@pytest.mark.parametrize(
    ("headers", "expected"),
    [
        ({"X-Proxy-Secret": SECRET, "X-Real-IP": "203.0.113.9"}, "203.0.113.9"),
        ({"X-Proxy-Secret": SECRET, "X-Real-IP": "2001:db8:1:2:aaaa::1"}, "2001:db8:1:2::/64"),
        ({"X-Proxy-Secret": SECRET, "X-Real-IP": "2001:db8:1:2:bbbb::9"}, "2001:db8:1:2::/64"),
        ({"X-Proxy-Secret": SECRET, "X-Real-IP": "::ffff:203.0.113.9"}, "203.0.113.9"),
        # Without the right secret, the header is only a claim.
        ({"X-Real-IP": "203.0.113.9"}, PEER),
        ({"X-Proxy-Secret": "", "X-Real-IP": "203.0.113.9"}, PEER),
        ({"X-Proxy-Secret": "p" * 31, "X-Real-IP": "203.0.113.9"}, PEER),
        ({"X-Proxy-Secret": "\u00e9", "X-Real-IP": "203.0.113.9"}, PEER),
        ({"X-Forwarded-For": "203.0.113.9"}, PEER),
        ({"X-Proxy-Secret": SECRET}, PEER),
        ({"X-Proxy-Secret": SECRET, "X-Real-IP": "not-an-address"}, PEER),
    ],
)
def test_address_that_is_counted(headers: dict[str, str], expected: str) -> None:
    assert address(headers) == expected


def test_no_configured_secret_trusts_nobody() -> None:
    assert address({"X-Proxy-Secret": "", "X-Real-IP": "203.0.113.9"}, secret=None) == PEER
    assert address({}, peer=None) == "unknown"


@pytest.mark.usefixtures("app_login")
def test_eleventh_attempt_in_a_minute_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me = Browser(app)
        # One after another, to see the count go down.
        for left in range(9, -1, -1):
            status, _ = await me.send("POST", "/auth/login", WRONG)
            assert status == 401
            assert me.headers["X-RateLimit-Limit"] == "10"
            assert me.headers["X-RateLimit-Remaining"] == str(left)
            assert "Retry-After" not in me.headers

        # Signup shares the limit, so switching routes does not help.
        for path in ("/auth/login", "/auth/signup"):
            status, error = await me.send("POST", path, WRONG)
            assert (status, error["error"]["code"]) == (429, "RATE_LIMIT")
            assert 0 < int(me.headers["Retry-After"]) <= 60
            assert 0 < int(me.headers["X-RateLimit-Reset"]) - time.time() <= 61

        assert (await Browser(app).send("POST", "/auth/login", WRONG))[0] == 401
        status, _ = await me.send("GET", "/me")
        assert status == 401
        assert "X-RateLimit-Limit" not in me.headers

    with_app(monkeypatch, work)


@pytest.mark.usefixtures("app_login")
def test_faked_address_does_not_reset_the_count(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me = Browser(app)
        results = await asyncio.gather(
            *(me.send("POST", "/auth/login", {}, X_Real_IP=f"203.0.113.{n}") for n in range(12))
        )
        assert sorted(status for status, _ in results) == [400] * 10 + [429] * 2

    with_app(monkeypatch, work)


@pytest.mark.usefixtures("app_login")
def test_visitors_behind_the_proxy_are_counted_apart(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        proxy = Browser(app)
        block = f"2001:db8:{secrets.token_hex(2)}"
        results = await asyncio.gather(
            *(
                proxy.send(
                    "POST", "/auth/login", {}, X_Proxy_Secret=SECRET, X_Real_IP=f"{block}:{n}::1"
                )
                for n in range(12)
            )
        )
        assert {status for status, _ in results} == {400}

    with_app(monkeypatch, work)


@pytest.mark.usefixtures("app_login")
def test_login_is_refused_while_redis_is_down(monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        status, error = await Browser(app).send("POST", "/auth/login", WRONG)
        assert (status, error["error"]["code"]) == (502, "UPSTREAM_REDIS_UNAVAILABLE")

    # Nothing listens on port 1.
    with_app(monkeypatch, work, "redis://127.0.0.1:1/0")
