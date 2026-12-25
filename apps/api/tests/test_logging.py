import asyncio
import json
import logging
from collections.abc import Iterator
from typing import Any
from uuid import UUID

import pytest
import structlog
from fastapi import FastAPI
from starlette.types import ASGIApp, Message

from tests.browser import Browser, with_app
from twiggy.telemetry.logging import configure_logging
from twiggy.transport.request_id import RequestIdMiddleware

type Capture = pytest.CaptureFixture[str]


@pytest.fixture(autouse=True)
def restore_logging() -> Iterator[None]:
    root = logging.getLogger()
    handlers, level = root.handlers, root.level
    yield
    root.handlers = handlers
    root.setLevel(level)
    structlog.reset_defaults()


def lines(capsys: Capture) -> list[dict[str, Any]]:
    return [json.loads(line) for line in capsys.readouterr().out.splitlines()]


def build() -> RequestIdMiddleware:
    app = FastAPI()

    @app.get("/invite/{share}")
    async def invite(share: str) -> dict[str, str]:
        structlog.get_logger().info("inside")
        return {}

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("broken")

    return RequestIdMiddleware(app)


def get(path: str, request_id: str | None = None) -> tuple[int, dict[str, str]]:
    sent: list[Message] = []

    async def receive() -> Message:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: Message) -> None:
        sent.append(message)

    scope = {
        "type": "http",
        "method": "GET",
        "path": path,
        "query_string": b"",
        "headers": [(b"x-request-id", request_id.encode())] if request_id else [],
    }
    try:
        asyncio.run(build()(scope, receive, send))
    except RuntimeError as exc:
        assert str(exc) == "broken"
    start = sent[0]
    return start["status"], {k.decode(): v.decode() for k, v in start["headers"]}


def test_id_is_generated_when_absent() -> None:
    status, headers = get("/invite/abc")
    assert status == 200
    assert UUID(headers["x-request-id"]).version == 7


def test_given_id_is_kept() -> None:
    assert get("/invite/abc", "trace_1-A")[1]["x-request-id"] == "trace_1-A"


@pytest.mark.parametrize("bad", ["a b", 'a"}', "x" * 129])
def test_unsafe_id_is_replaced(bad: str) -> None:
    assert UUID(get("/invite/abc", bad)[1]["x-request-id"]).version == 7


def test_id_is_on_every_log_line_and_the_raw_path_on_none(capsys: Capture) -> None:
    configure_logging("info")
    get("/invite/sharesecret", "trace-1")
    out = lines(capsys)
    assert [line["event"] for line in out] == ["inside", "request"]
    assert {line["request_id"] for line in out} == {"trace-1"}
    assert out[1]["route"] == "/invite/{share}"
    assert out[1]["status"] == 200
    assert "sharesecret" not in json.dumps(out)


def test_id_does_not_leak_into_later_logs(capsys: Capture) -> None:
    configure_logging("info")
    get("/invite/abc", "trace-1")
    structlog.get_logger().info("after")
    assert "request_id" not in lines(capsys)[-1]


def test_crash_keeps_the_id_and_is_logged(capsys: Capture) -> None:
    configure_logging("info")
    status, headers = get("/boom", "trace-1")
    assert (status, headers["x-request-id"]) == (500, "trace-1")
    failed, request = lines(capsys)
    assert failed["event"] == "request_failed"
    assert "RuntimeError: broken" in failed["exception"]
    assert request["status"] == 500


def test_sensitive_fields_are_redacted_at_any_depth(capsys: Capture) -> None:
    configure_logging("info")
    structlog.get_logger().info(
        "login",
        password="hunter2",
        headers={"Authorization": "Bearer hunter2", "accept": "json"},
        tries=[{"share_token": "hunter2"}],
        city="pune",
    )
    (line,) = lines(capsys)
    assert "hunter2" not in json.dumps(line)
    assert line["headers"]["accept"] == "json"
    assert line["city"] == "pune"


def test_library_logs_are_json_and_level_applies(capsys: Capture) -> None:
    configure_logging("warning")
    logging.getLogger("some.library").info("quiet")
    logging.getLogger("some.library").warning("loud %s", "message")
    (line,) = lines(capsys)
    assert (line["event"], line["level"], line["logger"]) == (
        "loud message",
        "warning",
        "some.library",
    )


@pytest.mark.usefixtures("app_login")
def test_passwords_are_never_logged_or_repeated(
    capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def work(app: ASGIApp) -> str:
        me = Browser(app)
        answers = []
        for path, email, password, expected in (
            ("signup", "log@x.in", "Hunter-2", 422),
            ("signup", "log@x.in", "hunter-hunter-hunter", 422),
            ("signup", "log@x.in", "Hunter2222222!", 422),
            ("signup", "not an email", "Mango-Hunter-42", 422),
            ("signup", "log@x.in", "Mango-Hunter-42", 201),
            ("login", "log@x.in", "Mango-Hunter-43", 401),
            ("login", "log@x.in", "Mango-Hunter-42", 200),
        ):
            status, body = await me.send(
                "POST", f"/auth/{path}", {"email": email, "password": password}
            )
            assert status == expected, password
            answers.append(json.dumps(body))
        return "".join(answers)

    configure_logging("debug")
    answers = with_app(monkeypatch, work)
    output = capsys.readouterr()
    logged = output.out + output.err
    assert logged.count('"event": "request"') == 7
    assert "hunter" not in (answers + logged).lower()
