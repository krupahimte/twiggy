"""Session cookies: flags, renewal and removal."""

import asyncio
from http.cookies import Morsel, SimpleCookie

import pytest
from fastapi import FastAPI, HTTPException, Request
from pydantic import SecretStr

from tests.helpers import call
from tests.test_config import REQUIRED
from twiggy.main import create_app
from twiggy.transport.cookies import (
    CookieMiddleware,
    csrf_token,
    end_session,
    keep_session,
    session_id_from,
)

SECRET = SecretStr("server-secret")
SESSION = SecretStr("raw-session-id")
WEEK = str(7 * 24 * 60 * 60)


def build(secure: bool = True) -> FastAPI:
    app = FastAPI()
    app.add_middleware(CookieMiddleware, secret=SECRET, secure=secure)

    @app.get("/keep")
    async def keep(request: Request) -> None:
        keep_session(request, SESSION)

    @app.get("/keep-then-fail")
    async def fail(request: Request) -> None:
        keep_session(request, SESSION)
        raise HTTPException(404)

    @app.get("/end")
    async def end(request: Request) -> None:
        end_session(request)

    @app.get("/plain")
    async def plain(request: Request) -> bool:
        return session_id_from(request) is None

    return app


def cookies(path: str, secure: bool = True) -> dict[str, Morsel[str]]:
    _, headers, _ = asyncio.run(call(build(secure), "GET", path))
    jar: SimpleCookie = SimpleCookie()
    for value in headers.getlist("set-cookie"):
        jar.load(value)
    return dict(jar)


def test_cookie_values_and_flags() -> None:
    jar = cookies("/keep")
    assert jar.keys() == {"twg_session", "twg_csrf"}
    session, csrf = jar["twg_session"], jar["twg_csrf"]
    assert session.value == "raw-session-id"
    assert session["httponly"]
    # The page has to read this one.
    assert not csrf["httponly"]
    assert csrf.value == csrf_token(SESSION, SECRET)
    for cookie in jar.values():
        assert cookie["samesite"] == "lax"
        assert cookie["path"] == "/"
        assert cookie["max-age"] == WEEK
        assert cookie["domain"] == ""


@pytest.mark.parametrize("path", ["/keep", "/end"])
@pytest.mark.parametrize("secure", [True, False])
def test_secure_flag_follows_the_setting(path: str, secure: bool) -> None:
    assert [bool(c["secure"]) for c in cookies(path, secure).values()] == [secure, secure]


@pytest.mark.parametrize(
    ("stage", "secure"), [("local", False), ("preview", True), ("production", True)]
)
def test_real_app_sets_secure_everywhere_but_local(
    monkeypatch: pytest.MonkeyPatch, stage: str, secure: bool
) -> None:
    for name, value in REQUIRED.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("TWIGGY_ENV", stage)
    monkeypatch.setattr("twiggy.main.configure_logging", lambda level: None)
    monkeypatch.setattr("twiggy.main.trace.set_tracer_provider", lambda provider: None)
    app = create_app().app
    assert isinstance(app, FastAPI)
    (found,) = [m for m in app.user_middleware if "secure" in m.kwargs]
    assert found.kwargs["secure"] is secure


def test_error_responses_renew_the_cookies_too() -> None:
    assert cookies("/keep-then-fail").keys() == {"twg_session", "twg_csrf"}


def test_ending_a_session_clears_both_cookies() -> None:
    jar = cookies("/end")
    assert {(name, c.value, c["max-age"]) for name, c in jar.items()} == {
        ("twg_session", "", "0"),
        ("twg_csrf", "", "0"),
    }


def test_other_responses_set_no_cookies() -> None:
    assert cookies("/plain") == {}


def test_csrf_token_depends_on_the_session_and_the_secret() -> None:
    token = csrf_token(SESSION, SECRET)
    assert token == csrf_token(SESSION, SECRET)
    assert token != csrf_token(SecretStr("other"), SECRET)
    assert token != csrf_token(SESSION, SecretStr("other"))
    assert "raw-session-id" not in token
