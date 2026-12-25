import asyncio
import json
import os
import subprocess
import sys
from collections.abc import MutableMapping
from typing import Any

import pytest
from fastapi import FastAPI
from opentelemetry import trace
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from twiggy.telemetry.tracing import build_tracer_provider
from twiggy.transport.request_id import RequestIdMiddleware


def test_local_spans_are_one_json_line_each(capsys: pytest.CaptureFixture[str]) -> None:
    tracer = build_tracer_provider("local").get_tracer("test")
    with tracer.start_as_current_span("outer"), tracer.start_as_current_span("inner"):
        pass
    spans = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [span["name"] for span in spans] == ["inner", "outer"]
    assert spans[0]["context"]["trace_id"] == spans[1]["context"]["trace_id"]
    assert spans[0]["resource"]["attributes"]["service.name"] == "twiggy-api"


@pytest.mark.parametrize("env", ["preview", "production"])
def test_deployed_spans_are_not_printed(env: str, capsys: pytest.CaptureFixture[str]) -> None:
    with build_tracer_provider(env).get_tracer("test").start_as_current_span("quiet"):
        pass
    assert capsys.readouterr().out == ""


def request_span(path: str) -> ReadableSpan:
    app = FastAPI()

    @app.get("/invite/{share}")
    async def invite(share: str) -> None: ...

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("broken")

    async def receive() -> MutableMapping[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: MutableMapping[str, Any]) -> None: ...

    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    scope = {
        "type": "http",
        "method": "GET",
        "path": path,
        "query_string": b"",
        "headers": [(b"x-request-id", b"trace-1")],
    }
    wrapped = RequestIdMiddleware(app, provider.get_tracer("test"))
    try:
        asyncio.run(wrapped(scope, receive, send))
    except RuntimeError as exc:
        assert str(exc) == "broken"
    (span,) = exporter.get_finished_spans()
    return span


def test_request_span_carries_the_request_id_and_not_the_raw_path() -> None:
    span = request_span("/invite/sharesecret")
    assert span.name == "GET /invite/{share}"
    assert span.attributes is not None
    assert span.attributes["twiggy.request_id"] == "trace-1"
    assert span.attributes["http.response.status_code"] == 200
    assert "sharesecret" not in span.to_json()


# Runs in its own process, because the tracer provider can be set only once.
REAL_APP = """
import asyncio
from twiggy.main import create_app

async def receive():
    return {"type": "http.request", "body": b"", "more_body": False}

async def send(message):
    pass

scope = {"type": "http", "method": "GET", "path": "/invite/sharesecret",
         "query_string": b"q=sharesecret", "headers": []}
asyncio.run(create_app()(scope, receive, send))
"""


def test_real_app_never_prints_the_raw_url() -> None:
    env = os.environ | {
        "TWIGGY_ENV": "local",
        "DATABASE_URL": "postgresql://localhost/unused",
        "REDIS_URL": "redis://localhost",
        "SESSION_SECRET": "x",
        "TWIGGY_FIELD_KEY": "x",
        "EVAL_SERVICE_SECRET": "x",
        "ALLOWED_ORIGINS": "http://localhost:3000",
        "GEMINI_API_KEY": "x",
        "GROQ_API_KEY": "x",
    }
    done = subprocess.run(
        [sys.executable, "-c", REAL_APP], env=env, capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 0, done.stderr
    rows = [json.loads(line) for line in done.stdout.splitlines()]
    assert len([row for row in rows if "context" in row]) == 1
    assert len([row for row in rows if row.get("event") == "request"]) == 1
    assert "sharesecret" not in done.stdout + done.stderr


def test_failed_request_marks_the_span() -> None:
    span = request_span("/boom")
    assert span.status.status_code is trace.StatusCode.ERROR
