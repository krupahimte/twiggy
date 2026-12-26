"""Stand-ins for Gemini and Groq that answer over the real adapters, without a network."""

import json
from collections.abc import Callable
from typing import Any

import httpx2

SAFE = '{"safe": true, "breaks": []}'
# Returns a status and, for a 200, the text of the answer.
Reply = Callable[[str, Any], tuple[int, str]]


class FakeProviders:
    """Answers each request with `reply(model, body)`. By default, every order is fine."""

    def __init__(self, reply: Reply = lambda model, body: (200, SAFE)) -> None:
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
            part = {"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}
            return httpx2.Response(200, json={"candidates": [part]})
        choice = {"message": {"content": text}, "finish_reason": "stop"}
        return httpx2.Response(200, json={"choices": [choice]})

    def client(self) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(transport=httpx2.MockTransport(self))
