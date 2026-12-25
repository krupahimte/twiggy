"""Which state-changing requests are let through."""

import asyncio

import pytest
from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import SecretStr

from tests.helpers import call
from twiggy.domain.errors import CsrfMismatchError
from twiggy.transport.cookies import csrf_token
from twiggy.transport.csrf import CsrfGuard

SECRET = SecretStr("server-secret")
SITE = "https://genie.example"
LOGIN = "/api/v1/auth/login"
CHANGE = "/api/v1/tokens"
TOKEN = csrf_token(SecretStr("mine"), SECRET)
OTHER = csrf_token(SecretStr("someone-else"), SECRET)


def status(
    method: str, path: str, headers: dict[str, str], preview_suffix: str | None = None
) -> int:
    app = FastAPI()
    guard = CsrfGuard(SECRET, (SITE, "http://localhost:3000"), preview_suffix)
    router = APIRouter(prefix="/api/v1", dependencies=[Depends(guard)])

    @router.api_route("/{path:path}", methods=["GET", "POST", "PATCH", "PUT", "DELETE"])
    async def anything(path: str) -> None: ...

    @app.exception_handler(CsrfMismatchError)
    async def refuse(request: Request, exc: CsrfMismatchError) -> JSONResponse:
        return JSONResponse({"code": exc.code}, exc.status)

    app.include_router(router)
    code, _, body = asyncio.run(call(app, method, path, headers))
    if code != 200:
        assert body == b'{"code":"AUTH_CSRF_MISMATCH"}'
    return code


def signed_in(csrf: str | None = TOKEN, header: str | None = TOKEN) -> dict[str, str]:
    cookie = "twg_session=mine" + (f"; twg_csrf={csrf}" if csrf is not None else "")
    return {"Cookie": cookie} | ({"X-CSRF-Token": header} if header is not None else {})


@pytest.mark.parametrize("method", ["POST", "PATCH", "PUT", "DELETE"])
def test_change_needs_the_matching_token(method: str) -> None:
    assert status(method, CHANGE, signed_in()) == 200
    assert status(method, CHANGE, signed_in(header=None)) == 403


@pytest.mark.parametrize(
    "headers",
    [
        signed_in(csrf=None),
        signed_in(csrf="", header=""),
        signed_in(header="wrong"),
        signed_in(csrf="wrong"),
        # An attacker who can plant cookies still cannot make a value that fits the session.
        signed_in(csrf="planted", header="planted"),
        signed_in(csrf=OTHER, header=OTHER),
        signed_in(header="\u00e9"),
        signed_in(header=None) | {"Origin": SITE},
    ],
)
def test_wrong_or_missing_token_is_refused(headers: dict[str, str]) -> None:
    assert status("POST", CHANGE, headers) == 403


def test_reading_needs_no_token() -> None:
    assert status("GET", CHANGE, signed_in(csrf=None, header=None)) == 200


def test_bearer_token_skips_the_check_but_other_schemes_do_not() -> None:
    cookies = signed_in(csrf=None, header=None)
    assert status("POST", CHANGE, {"Authorization": "Bearer twg_x"}) == 200
    assert status("POST", CHANGE, cookies | {"Authorization": "bearer twg_x"}) == 200
    assert status("POST", CHANGE, cookies | {"Authorization": "Basic eDp4"}) == 403


@pytest.mark.parametrize("path", [LOGIN, "/api/v1/auth/signup"])
@pytest.mark.parametrize(
    ("origin", "expected"),
    [
        (SITE, 200),
        ("http://localhost:3000", 200),
        (None, 403),
        ("null", 403),
        ("https://evil.example", 403),
        (SITE + ".evil.example", 403),
        ("http://genie.example", 403),
        ("https://app-myteam.vercel.app", 403),
    ],
)
def test_signing_in_needs_an_allowed_origin(path: str, origin: str | None, expected: int) -> None:
    assert status("POST", path, {"Origin": origin} if origin else {}) == expected


def test_signing_in_ignores_a_leftover_session_and_a_bearer_token() -> None:
    assert status("POST", LOGIN, signed_in(csrf=None, header=None) | {"Origin": SITE}) == 200
    assert status("POST", LOGIN, signed_in() | {"Authorization": "Bearer twg_x"}) == 403


@pytest.mark.parametrize(
    ("origin", "expected"),
    [
        ("https://genie-git-main-myteam.vercel.app", 200),
        (SITE, 200),
        ("https://-myteam.vercel.app", 403),
        ("http://genie-myteam.vercel.app", 403),
        ("https://genie-otherteam.vercel.app", 403),
        ("https://evil.example/-myteam.vercel.app", 403),
        ("https://evil.example?a-myteam.vercel.app", 403),
        ("https://a.b-myteam.vercel.app", 403),
        ("https://genie-myteam.vercel.app.evil.example", 403),
        ("https://genie-myteamXvercel.app", 403),
    ],
)
def test_preview_suffix(origin: str, expected: int) -> None:
    assert status("POST", LOGIN, {"Origin": origin}, "-myteam.vercel.app") == expected
