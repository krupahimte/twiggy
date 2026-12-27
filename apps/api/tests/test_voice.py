"""Voice mode: who may agree, what is kept, and what is never kept."""

import json
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import select, text
from starlette.types import ASGIApp

from tests.browser import Browser, with_app
from tests.helpers import call
from tests.llm import FakeProviders
from tests.test_bearer import bearer
from tests.test_cart_routes import menu
from tests.test_config import REQUIRED
from tests.test_guardrail_log import records
from tests.test_order_place import previewed
from tests.test_order_preview import customer, fill, rows
from tests.test_token_routes import new_token, signed_in
from twiggy.db.models import SessionLog, VoiceSession
from twiggy.db.session import create_owner_engine
from twiggy.services.rate_limit_service import AGENT_PER_USER


async def heard(me: Browser, confirmation: str, said: str) -> tuple[int, Any]:
    body = {"transcript": said, "pending_confirmation_id": confirmation}
    return await me.send("POST", "/voice/confirm", body)


def test_the_check_decides_and_never_orders(
    app_login: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, my_id = await customer(app)
        await fill(me, ids["idli"])
        shown = await previewed(me)
        assert await heard(me, shown, "Yes.") == (200, {"accepted": True, "reason": None})
        no = (200, {"accepted": False, "reason": "no_phrase_match"})
        assert await heard(me, shown, "Two more rotis") == no
        assert await records(my_id) == []
        assert await heard(me, shown, "yes, Ramesh owes me money") == no
        (kept,) = await records(my_id)
        assert kept["violation_type"] == "voice_false_confirm"
        assert kept["payload"] == {"confirmation_id": shown}
        assert (await me.send("GET", "/orders"))[1]["items"] == []

        status, answer = await heard(me, str(uuid4()), "yes")
        assert (status, answer["error"]["code"]) == (410, "CONFIRMATION_EXPIRED")
        other, _ = await customer(app)
        status, answer = await heard(other, shown, "yes")
        assert (status, answer["error"]["code"]) == (422, "CONFIRMATION_FOREIGN")

    with_app(monkeypatch, work)


def test_phrases_come_from_settings(app_login: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VOICE_CONFIRM_PHRASES", "haan kar de, do it")
    ids = menu(idli={})

    async def work(app: ASGIApp) -> None:
        me, _ = await customer(app)
        await fill(me, ids["idli"])
        shown = await previewed(me)
        assert (await me.send("GET", "/voice/phrases"))[1] == {"phrases": ["haan kar de", "do it"]}
        assert (await heard(me, shown, "Haan kar de!"))[1]["accepted"]
        assert not (await heard(me, shown, "yes"))[1]["accepted"]

    with_app(monkeypatch, work)


async def sessions(user_id: object) -> list[Any]:
    return await rows(
        select(VoiceSession.__table__).where(VoiceSession.__table__.c.user_id == user_id)
    )


def test_a_session_ends_once(app_login: None, monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me, my_id = await signed_in(app, "voice")
        body = {"stt_provider": "groq_whisper", "tts_provider": "none"}
        status, mine = await me.send("POST", "/voice/sessions", body)
        assert status == 201
        path = f"/voice/sessions/{mine['id']}/end"
        for reason in ("timeout", "user_exit"):
            assert (await me.send("POST", path, {"ended_reason": reason}))[0] == 204
        (row,) = await sessions(my_id)
        assert (row.ended_reason, row.duration_sec, row.tts_provider) == ("timeout", 0, "none")
        other, _ = await signed_in(app, "voice-other")
        status, answer = await other.send("POST", path, {"ended_reason": "error"})
        assert (status, answer["error"]["code"]) == (410, "VOICE_SESSION_EXPIRED")

    with_app(monkeypatch, work)


TURN: dict[str, Any] = {
    "session_id": str(uuid4()),
    "turn_index": 3,
    "user_message": "order my usual",
    "system_prompt": "You are Genie.",
    "tool_definitions": [
        {"name": "view_cart", "description": "Show it.", "parameters": {"type": "object"}}
    ],
    "llm_model": "gemini-x",
    "llm_provider": "gemini",
    "llm_params": {"temperature": 0, "seed": 1},
    "tool_calls": [{"name": "view_cart", "arguments": {}, "result": {"items": []}, "ms": 12}],
    "final_output": "Your cart is empty.",
    "latency_ms": 840,
}


def test_a_spoken_turn_is_kept_as_it_was(app_login: None, monkeypatch: pytest.MonkeyPatch) -> None:
    async def work(app: ASGIApp) -> None:
        me, my_id = await signed_in(app, "turns")
        _, voice = await me.send("POST", "/voice/sessions", {"stt_provider": "web_speech"})
        token = bearer((await new_token(me))["token"])

        async def keep(authorization: str, **headers: str) -> int:
            given = {"Content-Type": "application/json", "Authorization": authorization} | headers
            body = json.dumps(TURN | {"voice_session_id": voice["id"]}).encode()
            status, _, _ = await call(app, "POST", "/internal/agent/turns", given, body)
            return status

        secret = {"X-Proxy-Secret": REQUIRED["PROXY_SECRET"]}
        assert await keep(token) == 403
        assert await keep(token, **secret) == 204
        table = SessionLog.__table__
        mine = select(table).where(table.c.user_id == my_id)
        (row,) = await rows(mine)
        assert row.source == "voice"
        assert str(row.voice_session_id) == voice["id"]
        for name, value in TURN.items():
            assert (str(row.session_id) if name == "session_id" else getattr(row, name)) == value
        assert [one.transcript_turns for one in await sessions(my_id)] == [1]

        # Nobody can add to someone else's session.
        other, _ = await signed_in(app, "turns-other")
        assert await keep(bearer((await new_token(other))["token"]), **secret) == 410

        engine = create_owner_engine()
        async with engine.begin() as conn:
            old = text("UPDATE session_logs SET created_at = now() - interval '31 days'")
            await conn.execute(old)
        await engine.dispose()
        assert await keep(token, **secret) == 204
        assert len(await rows(mine)) == 1

        # Keeping turns doesn't use up what the user may ask in a minute.
        for _ in range(AGENT_PER_USER.requests):
            assert await keep(token, **secret) == 204

    with_app(monkeypatch, work)


async def speak(me: Browser, audio: bytes, media_type: str = "audio/webm;codecs=opus") -> Any:
    given = {
        "Origin": "https://a.example",
        "Content-Type": media_type,
        "Cookie": "; ".join(f"{k}={v}" for k, v in me.cookies.items()),
        "X-CSRF-Token": me.cookies["twg_csrf"],
    }
    status, _, content = await call(me.app, "POST", "/api/v1/voice/stt-fallback", given, audio)
    answer = json.loads(content)
    return status, answer["error"]["code"] if "error" in answer else answer["transcript"]


def test_a_recording_becomes_text_and_nothing_else(
    app_login: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    providers = FakeProviders()

    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, "speech")
        assert await speak(me, b"SOUND") == (200, "Spicy paneer under 300.")
        (sent,) = providers.recordings
        assert b"SOUND" in sent and b"whisper-large-v3-turbo" in sent and b"speech.webm" in sent
        # What Whisper itself takes for noise, or guessed.
        for unclear in (("Yes.", 0.9, -0.2), ("Confirm.", 0.1, -1.6)):
            providers.heard = unclear
            assert await speak(me, b"SOUND") == (200, "")
        for audio, kind in (
            (b"", "audio/webm"),
            (b"x", "text/html"),
            (b"x" * 600_001, "audio/ogg"),
        ):
            assert await speak(me, audio, kind) == (422, "VALIDATION_OUT_OF_RANGE")
        assert len(providers.recordings) == 3
        providers.hearing_status = 500
        assert await speak(me, b"SOUND") == (503, "VOICE_FALLBACK_UNAVAILABLE")
        # Once more after a 5xx, and never after a refusal.
        assert len(providers.recordings) == 5
        providers.hearing_status = 429
        assert await speak(me, b"SOUND") == (503, "VOICE_FALLBACK_UNAVAILABLE")
        assert len(providers.recordings) == 6

    with_app(monkeypatch, work, providers=providers)


@pytest.mark.parametrize(("name", "status"), [("VOICE_STT_FALLBACK", 503), ("VOICE_ENABLED", 404)])
def test_it_can_be_turned_off(
    app_login: None, monkeypatch: pytest.MonkeyPatch, name: str, status: int
) -> None:
    monkeypatch.setenv(name, "false")

    async def work(app: ASGIApp) -> None:
        me, _ = await signed_in(app, name.lower())
        assert (await speak(me, b"SOUND"))[0] == status

    with_app(monkeypatch, work)
