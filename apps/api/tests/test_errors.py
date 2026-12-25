"""Every failure has the documented shape and repeats nothing the caller sent."""

import asyncio
import json
from typing import Any

import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from starlette.exceptions import HTTPException

from tests.helpers import call
from twiggy.domain.errors import EmailTakenError, SessionExpiredError
from twiggy.transport.cookies import CookieMiddleware
from twiggy.transport.errors import SIGNUP_PATH, add_error_handlers
from twiggy.transport.request_id import RequestIdMiddleware
from twiggy_schemas.user import LoginRequest, ProfilePatchRequest, SignupRequest

LOGIN = "/api/v1/auth/login"
PROFILE = "/profile"
GOOD = {"email": "a@x.in", "password": "Mango-lassi-42"}


def build() -> RequestIdMiddleware:
    app = FastAPI(redirect_slashes=False)
    add_error_handlers(app)
    app.add_middleware(CookieMiddleware, secret=SecretStr("s"), secure=True)

    @app.post(SIGNUP_PATH)
    async def signup(body: SignupRequest) -> None: ...

    @app.post(LOGIN)
    async def login(body: LoginRequest) -> None: ...

    @app.patch(PROFILE)
    async def profile(body: ProfilePatchRequest) -> None: ...

    @app.get("/{kind}")
    async def fail(kind: str) -> None:
        raise {
            "taken": EmailTakenError({"hint": 1}),
            "expired": SessionExpiredError(),
            "teapot": HTTPException(418, "secret-detail"),
            "crash": RuntimeError("secret-detail"),
        }[kind]

    return RequestIdMiddleware(app)


def send(method: str, path: str, body: bytes = b"") -> tuple[int, dict[str, Any], list[str]]:
    headers = {"X-Request-ID": "req-1", "Content-Type": "application/json"}

    async def go() -> tuple[int, dict[str, Any], list[str]]:
        try:
            status, found, content = await call(build(), method, path, headers, body)
        except RuntimeError:
            pytest.fail("the response was not sent before the error was re-raised")
        assert found["x-request-id"] == "req-1"
        parsed = json.loads(content)
        assert parsed.keys() == {"error"}
        assert parsed["error"].keys() == {"code", "message", "details", "request_id"}
        assert parsed["error"]["request_id"] == "req-1"
        return status, parsed["error"], found.getlist("set-cookie")

    return asyncio.run(go())


@pytest.mark.parametrize(
    ("path", "body", "status", "code", "field"),
    [
        (SIGNUP_PATH, GOOD | {"password": "Short-1"}, 422, "AUTH_WEAK_PASSWORD", "password"),
        (SIGNUP_PATH, GOOD | {"password": "onlylowercase"}, 422, "AUTH_WEAK_PASSWORD", "password"),
        (SIGNUP_PATH, GOOD | {"password": "Aa1-" * 40}, 422, "VALIDATION_OUT_OF_RANGE", "password"),
        (SIGNUP_PATH, GOOD | {"password": 7}, 422, "VALIDATION_OUT_OF_RANGE", "password"),
        (
            SIGNUP_PATH,
            GOOD | {"password": "Mango-42\ud800aaaa"},
            422,
            "VALIDATION_OUT_OF_RANGE",
            "password",
        ),
        (LOGIN, GOOD | {"password": ""}, 422, "VALIDATION_OUT_OF_RANGE", "password"),
        (SIGNUP_PATH, GOOD | {"email": "nope"}, 422, "VALIDATION_EMAIL_INVALID", "email"),
        (SIGNUP_PATH, {"email": "a@x.in"}, 400, "VALIDATION_FIELD_REQUIRED", "password"),
        (SIGNUP_PATH, GOOD | {"hunter2": 1}, 422, "VALIDATION_FIELD_UNKNOWN", None),
        (PROFILE, {"diet": "carnivore"}, 422, "VALIDATION_ENUM_INVALID", "diet"),
        (PROFILE, {"allergens": ["dust"]}, 422, "VALIDATION_ENUM_INVALID", "allergens"),
        (PROFILE, {"city": None}, 422, "VALIDATION_OUT_OF_RANGE", None),
        (SIGNUP_PATH, ["not", "an", "object"], 422, "VALIDATION_OUT_OF_RANGE", None),
    ],
)
def test_invalid_input(path: str, body: object, status: int, code: str, field: str | None) -> None:
    method = "PATCH" if path == PROFILE else "POST"
    got, error, _ = send(method, path, json.dumps(body).encode())
    assert (got, error["code"]) == (status, code)
    assert error["details"] == {"fields": [{"field": field, "code": code}]}
    for sent in ("Short-1", "onlylowercase", "Aa1-", "nope", "hunter2", "carnivore", "dust"):
        assert sent not in json.dumps(error)


@pytest.mark.parametrize("body", [b'{"password": "hunter2"', b"\xff\xfe"])
def test_malformed_json(body: bytes) -> None:
    status, error, _ = send("POST", SIGNUP_PATH, body)
    assert (status, error["code"]) == (400, "VALIDATION_MALFORMED_JSON")
    assert "hunter2" not in json.dumps(error)


def test_typed_error_keeps_its_details() -> None:
    status, error, cookies = send("GET", "/taken")
    assert (status, error["code"], error["details"]) == (409, "AUTH_EMAIL_TAKEN", {"hint": 1})
    assert cookies == []


def test_expired_session_clears_the_cookies() -> None:
    status, error, cookies = send("GET", "/expired")
    assert (status, error["code"]) == (401, "AUTH_SESSION_EXPIRED")
    assert len(cookies) == 2
    assert all("Max-Age=0" in cookie for cookie in cookies)


@pytest.mark.parametrize(
    ("method", "path", "status", "code"),
    [
        ("GET", "/no/such/page", 404, "NOT_FOUND"),
        ("GET", SIGNUP_PATH, 405, "METHOD_NOT_ALLOWED"),
        ("POST", LOGIN + "/", 404, "NOT_FOUND"),
        ("GET", "/teapot", 500, "INTERNAL"),
    ],
)
def test_framework_errors(method: str, path: str, status: int, code: str) -> None:
    got, error, _ = send(method, path)
    assert (got, error["code"]) == (status, code)
    assert "secret-detail" not in json.dumps(error)
