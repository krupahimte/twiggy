"""Stand-ins for Gemini and Groq that answer over the real adapters, without a network."""

import asyncio
import json
import re
from collections.abc import Callable
from hashlib import sha256
from typing import Any

import httpx2
import pytest

from twiggy.services.critic_service import CriticService

# Returns a status and, for a 200, the text of the answer. A list is taken as Gemini's own parts.
Reply = Callable[[str, Any], tuple[int, str | list[Any]]]


def question(body: Any) -> Any:
    """The rules and dishes the critic was asked about, as either provider got them."""
    if "contents" in body:
        text = body["contents"][0]["parts"][0]["text"]
    else:
        text = body["messages"][1]["content"]
    return json.loads(text.removeprefix("<data>").removesuffix("</data>"))


def verdict(body: Any, **breaks: list[str]) -> str:
    """The critic's answer: these rules for the dishes with these names, and none for others."""
    found = [
        {"dish": d["dish"], "main_ingredients": [], "breaks": breaks.get(d["name"], [])}
        for d in question(body)["dishes"]
    ]
    return json.dumps({"dishes": found})


def meaning(text: str) -> list[float]:
    """A stand-in for an embedding: texts that share words are close to each other."""
    vector = [0.0] * 768
    # Never all zero, because such a vector has no direction to compare.
    for word in ["", *re.findall(r"[a-z]{3,}", text.lower())]:
        vector[int(sha256(word.encode()).hexdigest(), 16) % 768] += 1
    return vector


class FakeProviders:
    """Answers each request with `reply(model, body)`. By default, every order is fine."""

    def __init__(self, reply: Reply = lambda model, body: (200, verdict(body))) -> None:
        self.reply = reply
        self.asked: list[str] = []
        self.bodies: list[Any] = []
        # Kept apart, because they come from the background.
        self.embedded: list[str] = []
        self.embedding_status = 200
        self.recordings: list[bytes] = []
        # What Whisper hears next, as (text, no_speech_prob, avg_logprob).
        self.heard: tuple[str, float, float] = ("Spicy paneer under 300.", 0.01, -0.2)
        self.hearing_status = 200

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith("/audio/transcriptions"):
            return self._transcribe(request.content)
        body = json.loads(request.content)
        if request.url.path.endswith(":embedContent"):
            return self._embed(body)
        gemini = request.url.host == "generativelanguage.googleapis.com"
        model = request.url.path.split("/")[-1].split(":")[0] if gemini else body["model"]
        self.asked.append(model)
        self.bodies.append(body)
        status, text = self.reply(model, body)
        if status != 200:
            return httpx2.Response(status, json={"error": {"code": status}})
        if gemini:
            parts = [{"text": text}] if isinstance(text, str) else text
            candidate = {"content": {"parts": parts}, "finishReason": "STOP"}
            return httpx2.Response(200, json={"candidates": [candidate]})
        choice = {"message": {"content": text}, "finish_reason": "stop"}
        return httpx2.Response(200, json={"choices": [choice]})

    def _transcribe(self, content: bytes) -> httpx2.Response:
        self.recordings.append(content)
        if self.hearing_status != 200:
            return httpx2.Response(self.hearing_status, json={})
        text, no_speech, sure = self.heard
        segment = {"text": f" {text}", "no_speech_prob": no_speech, "avg_logprob": sure}
        return httpx2.Response(200, json={"text": text, "segments": [segment]})

    def _embed(self, body: Any) -> httpx2.Response:
        assert body["outputDimensionality"] == 768
        text = body["content"]["parts"][0]["text"]
        self.embedded.append(text)
        if self.embedding_status != 200:
            return httpx2.Response(self.embedding_status, json={})
        for prefix in ("title: none | text: ", "task: search result | query: "):
            text = text.removeprefix(prefix)
        return httpx2.Response(200, json={"embedding": {"values": meaning(text)}})

    def client(self) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(transport=httpx2.MockTransport(self))


def paused_review(patch: pytest.MonkeyPatch) -> tuple[asyncio.Event, asyncio.Event]:
    """Stop each order right after its review. Returns "it has stopped" and "let it go on"."""
    stopped, go_on = asyncio.Event(), asyncio.Event()
    review = CriticService.review

    async def slowly(*args: Any) -> Any:
        reviewed = await review(*args)
        stopped.set()
        await go_on.wait()
        return reviewed

    patch.setattr(CriticService, "review", slowly)
    return stopped, go_on
