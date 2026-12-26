"""Stand-ins for Gemini and Groq that answer over the real adapters, without a network."""

import asyncio
import json
from collections.abc import Callable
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


class FakeProviders:
    """Answers each request with `reply(model, body)`. By default, every order is fine."""

    def __init__(self, reply: Reply = lambda model, body: (200, verdict(body))) -> None:
        self.reply = reply
        self.asked: list[str] = []
        self.bodies: list[Any] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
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
