"""Turn every failure into the error envelope.

What the caller sent is never repeated, not even an unknown field name: it could be a password.
"""

from collections.abc import Sequence
from typing import Any

import structlog
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from pydantic import JsonValue
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse

from twiggy.domain.errors import (
    LlmExhaustedError,
    SessionExpiredError,
    TwiggyError,
    WeakPasswordError,
)
from twiggy.telemetry import metrics
from twiggy.transport.cookies import end_session
from twiggy_schemas.errors import ErrorBody, ErrorCode, ErrorResponse

SIGNUP_PATH = "/api/v1/auth/signup"
MESSAGES = {
    ErrorCode.AUTH_WEAK_PASSWORD: (
        "Use at least 12 characters, with 3 of: lowercase, uppercase, digit, symbol."
    ),
    ErrorCode.VALIDATION_EMAIL_INVALID: "This doesn't look like an email address.",
    ErrorCode.VALIDATION_FIELD_REQUIRED: "Something required is missing.",
    ErrorCode.VALIDATION_FIELD_UNKNOWN: "The request has a field we don't recognize.",
    ErrorCode.VALIDATION_OUT_OF_RANGE: "One of the values isn't allowed.",
    ErrorCode.VALIDATION_ENUM_INVALID: "One of the values isn't on the list of choices.",
    ErrorCode.VALIDATION_MALFORMED_JSON: "The request isn't valid JSON.",
    ErrorCode.NOT_FOUND: "There's nothing at this address.",
    ErrorCode.METHOD_NOT_ALLOWED: "This address doesn't support that method.",
    ErrorCode.INTERNAL: "Something went wrong on our side. Try again in a minute.",
}
BAD_REQUEST = {ErrorCode.VALIDATION_FIELD_REQUIRED, ErrorCode.VALIDATION_MALFORMED_JSON}
HTTP_CODES = {
    400: ErrorCode.VALIDATION_MALFORMED_JSON,
    404: ErrorCode.NOT_FOUND,
    405: ErrorCode.METHOD_NOT_ALLOWED,
    413: ErrorCode.VALIDATION_OUT_OF_RANGE,
}

log = structlog.stdlib.get_logger(__name__)


def _envelope(
    code: ErrorCode, message: str, status: int, details: dict[str, JsonValue] | None = None
) -> JSONResponse:
    request_id = structlog.contextvars.get_contextvars().get("request_id", "")
    error = ErrorBody(code=code, message=message, details=details or {}, request_id=request_id)
    return JSONResponse(ErrorResponse(error=error).model_dump(mode="json"), status)


def _code(kind: str, field: str | None, path: str) -> ErrorCode:
    if kind == "json_invalid":
        return ErrorCode.VALIDATION_MALFORMED_JSON
    if kind == "missing":
        return ErrorCode.VALIDATION_FIELD_REQUIRED
    if kind == "extra_forbidden":
        return ErrorCode.VALIDATION_FIELD_UNKNOWN
    if kind in ("enum", "literal_error"):
        return ErrorCode.VALIDATION_ENUM_INVALID
    if field == "email":
        return ErrorCode.VALIDATION_EMAIL_INVALID
    if (
        path == SIGNUP_PATH
        and field == "password"
        and kind in ("string_too_short", "too_short", "value_error")
    ):
        return WeakPasswordError.code
    return ErrorCode.VALIDATION_OUT_OF_RANGE


def problems(errors: Sequence[Any], path: str = "") -> list[tuple[str | None, ErrorCode]]:
    """List each field once, because an optional field reports the same mistake twice."""
    found: dict[str | None, ErrorCode] = {}
    for error in errors:
        kind, (_, *rest) = error["type"], error["loc"]
        named = rest and kind not in ("extra_forbidden", "json_invalid")
        field = str(rest[0]) if named else None
        found.setdefault(field, _code(kind, field, path))
    return list(found.items())


def summarize(
    found: list[tuple[str | None, ErrorCode]],
) -> tuple[ErrorCode, dict[str, JsonValue]]:
    """Return the first code, and the details that list every problem."""
    return found[0][1], {"fields": [{"field": field, "code": code} for field, code in found]}


async def _twiggy(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, TwiggyError)
    if isinstance(exc, SessionExpiredError):
        end_session(request)
    metrics.errors.add(1, {"code": exc.code.value})
    if exc.status >= 500:
        log.error("upstream_failed", code=exc.code, exc_info=exc)
    response = _envelope(exc.code, exc.message, exc.status, exc.details)
    if isinstance(exc, LlmExhaustedError):
        response.headers["Retry-After"] = str(exc.retry_after)
    return response


async def _validation(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    code, details = summarize(problems(exc.errors(), request.scope["path"]))
    status = 400 if code in BAD_REQUEST else 422
    return _envelope(code, MESSAGES[code], status, details)


async def _http(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, HTTPException)
    code = HTTP_CODES.get(exc.status_code, ErrorCode.INTERNAL)
    status = 500 if code is ErrorCode.INTERNAL else exc.status_code
    response = _envelope(code, MESSAGES[code], status)
    response.headers.update(exc.headers or {})
    return response


async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
    # The request ID middleware logs the traceback.
    return _envelope(ErrorCode.INTERNAL, MESSAGES[ErrorCode.INTERNAL], 500)


def add_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(TwiggyError, _twiggy)
    app.add_exception_handler(RequestValidationError, _validation)
    app.add_exception_handler(HTTPException, _http)
    app.add_exception_handler(Exception, _unexpected)
