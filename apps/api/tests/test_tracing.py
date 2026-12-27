import asyncio
import json
import os
import subprocess
import sys
from collections.abc import Iterator, MutableMapping
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from typing import Any

import pytest
from fastapi import FastAPI
from opentelemetry import trace
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from twiggy.telemetry.tracing import build_tracer_provider
from twiggy.transport.request_id import RequestIdMiddleware


@contextmanager
def collector(received: list[tuple[str, str | None, bytes]], header: str) -> Iterator[int]:
    """Listen for spans, and note the path, one header and the body of each request."""

    class Collector(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers["Content-Length"]))
            received.append((self.path, self.headers[header], body))
            self.send_response(200)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None: ...

    with HTTPServer(("127.0.0.1", 0), Collector) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        yield server.server_port
        server.shutdown()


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


# Starts the app, asks it one thing and stops it again, as a server does.
WHOLE_LIFE = """
import asyncio
from twiggy.main import create_app

async def main():
    app = create_app()
    to_app, from_app = asyncio.Queue(), asyncio.Queue()
    life = asyncio.create_task(app({"type": "lifespan"}, to_app.get, from_app.put))
    await to_app.put({"type": "lifespan.startup"})
    assert (await from_app.get())["type"] == "lifespan.startup.complete"

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        pass

    await app({"type": "http", "method": "GET", "path": "/nowhere",
               "query_string": b"", "headers": []}, receive, send)
    await to_app.put({"type": "lifespan.shutdown"})
    assert (await from_app.get())["type"] == "lifespan.shutdown.complete"
    print("stopped", flush=True)
    await life
    # Without the clean-up at the end of a process, which a killed server never gets to.
    import os
    os._exit(0)

asyncio.run(main())
"""


def test_the_last_spans_and_metrics_are_sent_before_the_server_stops() -> None:
    received: list[tuple[str, str | None, bytes]] = []
    with collector(received, "Authorization") as port:
        env = os.environ | {
            "TWIGGY_ENV": "local",
            "DATABASE_URL": "postgresql://127.0.0.1:1/unused",
            "REDIS_URL": "redis://127.0.0.1:1",
            "SESSION_SECRET": "x",
            "TWIGGY_FIELD_KEY": "x",
            "EVAL_SERVICE_SECRET": "x",
            "ALLOWED_ORIGINS": "http://localhost:3000",
            "GEMINI_API_KEY": "x",
            "GROQ_API_KEY": "x",
            "OTEL_EXPORTER_OTLP_ENDPOINT": f"http://127.0.0.1:{port}/otlp",
            "OTEL_EXPORTER_OTLP_HEADERS": "Authorization=Basic%20MTIzOmtleQ==",
        }
        done = subprocess.run(
            [sys.executable, "-c", WHOLE_LIFE], env=env, capture_output=True, text=True, timeout=60
        )
    assert done.returncode == 0, done.stderr
    assert {key for _, key, _ in received} == {"Basic MTIzOmtleQ=="}
    # Metrics are sent as well, in no fixed order.
    assert {path for path, _, _ in received} == {"/otlp/v1/traces", "/otlp/v1/metrics"}
    ((_, _, body),) = [one for one in received if one[0] == "/otlp/v1/traces"]
    (sent,) = ExportTraceServiceRequest.FromString(body).resource_spans
    assert [span.name for span in sent.scope_spans[0].spans] == ["GET"]
    assert "MTIzOmtleQ" not in done.stdout + done.stderr


def test_failed_request_marks_the_span_without_the_message() -> None:
    span = request_span("/boom")
    assert span.status.status_code is trace.StatusCode.ERROR
    assert span.attributes is not None
    assert span.attributes["error.type"] == "RuntimeError"
    assert "broken" not in span.to_json()


def test_spans_are_sent_to_the_endpoint_with_its_headers() -> None:
    received: list[tuple[str, str | None, bytes]] = []
    with collector(received, "x-honeycomb-team") as port:
        provider = build_tracer_provider(
            "production", f"http://127.0.0.1:{port}/", {"x-honeycomb-team": "key"}
        )
        with provider.get_tracer("test").start_as_current_span("sent"):
            pass
        provider.shutdown()

    ((path, key, body),) = received
    assert (path, key) == ("/v1/traces", "key")
    (sent,) = ExportTraceServiceRequest.FromString(body).resource_spans
    assert sent.scope_spans[0].spans[0].name == "sent"
