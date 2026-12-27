"""Turn a failed tool call into an answer, so the assistant can explain it or try again."""

import structlog
from mcp_types import CallToolResult, TextContent
from pydantic import JsonValue, ValidationError

from twiggy.domain.errors import TwiggyError
from twiggy.telemetry import metrics
from twiggy.transport.errors import MESSAGES, problems, summarize
from twiggy_schemas.errors import ErrorCode, ToolErrorBody, ToolErrorResponse

log = structlog.stdlib.get_logger(__name__)


def refusal(
    code: ErrorCode, message: str, details: dict[str, JsonValue] | None = None
) -> CallToolResult:
    error = ToolErrorBody(code=code, message=message, details=details or {})
    body = ToolErrorResponse(ok=False, error=error)
    return CallToolResult(
        content=[TextContent(type="text", text=body.model_dump_json())],
        structured_content=body.model_dump(mode="json"),
        is_error=True,
    )


def bad_arguments(exc: ValidationError) -> CallToolResult:
    # REST puts the part of the request in front, such as "body". A tool has only one part.
    errors = [error | {"loc": ("arguments", *error["loc"])} for error in exc.errors()]
    code, details = summarize(problems(errors))
    return refusal(code, MESSAGES[code], details)


def failure(exc: Exception) -> CallToolResult:
    if isinstance(exc, TwiggyError):
        metrics.errors.add(1, {"code": exc.code.value})
        if exc.status >= 500:
            log.error("upstream_failed", code=exc.code, exc_info=exc)
        return refusal(exc.code, exc.message, exc.details)
    metrics.errors.add(1, {"code": ErrorCode.INTERNAL.value})
    log.error("tool_failed", exc_info=exc)
    return refusal(ErrorCode.INTERNAL, MESSAGES[ErrorCode.INTERNAL])
