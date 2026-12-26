"""Both providers understand the same conversation. The answers copy the format of real ones."""

import asyncio
import json
from collections.abc import Callable
from typing import Any

import httpx2
import pytest
from pydantic import SecretStr

from twiggy.domain.llm import (
    AssistantMessage,
    BadAnswerError,
    Completion,
    Prompt,
    ProviderBusyError,
    ProviderDownError,
    ProviderError,
    ProviderRefusedError,
    ProviderUnreachableError,
    ToolCall,
    ToolResult,
    ToolSpec,
    UserMessage,
)
from twiggy.services.llm.gemini import UNSIGNED, Gemini
from twiggy.services.llm.groq import Groq

SCHEMA: Any = {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]}
SEARCH = ToolSpec("search", "Find restaurants.", SCHEMA)
ASK = Prompt(system="Be brief.", messages=(UserMessage("Eat in Pune"),), tools=(SEARCH,), seed=7)
KEY = "very-secret"

GEMINI_CALL = {
    "candidates": [
        {
            "content": {
                "parts": [
                    {"text": "Let me think.", "thought": True},
                    {
                        "functionCall": {"name": "search", "args": {"city": "Pune"}, "id": "c1"},
                        "thoughtSignature": "sig",
                    },
                ],
                "role": "model",
            },
            "finishReason": "STOP",
            "index": 0,
        }
    ],
    "usageMetadata": {
        "promptTokenCount": 49,
        "candidatesTokenCount": 14,
        "thoughtsTokenCount": 6,
        "serviceTier": "standard",
    },
}
GROQ_CALL = {
    "id": "chatcmpl-1",
    "choices": [
        {
            "index": 0,
            "message": {
                "role": "assistant",
                "reasoning": "We need to search.",
                "tool_calls": [
                    {
                        "id": "c1",
                        "type": "function",
                        "function": {"name": "search", "arguments": '{"city":"Pune"}'},
                    }
                ],
            },
            "finish_reason": "tool_calls",
        }
    ],
    "usage": {"prompt_tokens": 49, "completion_tokens": 20},
}
Kind = type[Gemini] | type[Groq]
Handler = Callable[[httpx2.Request], httpx2.Response]


def ask(kind: Kind, handler: Handler, prompt: Prompt = ASK) -> Completion:
    async def go() -> Completion:
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
            return await kind(http, SecretStr(KEY)).send("some-model", prompt)

    return asyncio.run(go())


def sent(kind: Kind, answer: object, prompt: Prompt = ASK) -> tuple[httpx2.Request, Any]:
    """Return the request a provider would get, and its body."""
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=answer)

    ask(kind, handler, prompt)
    return seen[0], json.loads(seen[0].content)


def gemini_text(text: str, finish: str = "STOP") -> dict[str, Any]:
    return {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": finish}]}


def groq_text(text: str, finish: str = "stop") -> dict[str, Any]:
    return {"choices": [{"message": {"content": text}, "finish_reason": finish}]}


@pytest.mark.parametrize(
    ("kind", "answer", "signature"), [(Gemini, GEMINI_CALL, "sig"), (Groq, GROQ_CALL, None)]
)
def test_a_tool_call_looks_the_same_from_both(
    kind: Kind, answer: object, signature: str | None
) -> None:
    assert ask(kind, lambda _: httpx2.Response(200, json=answer)) == Completion(
        provider=kind.name,
        model="some-model",
        text="",
        tool_calls=(ToolCall("c1", "search", {"city": "Pune"}, signature),),
        cut_off=False,
        input_tokens=49,
        output_tokens=20,
    )


def test_gemini_request() -> None:
    request, body = sent(Gemini, GEMINI_CALL)
    assert request.url.path == "/v1beta/models/some-model:generateContent"
    assert request.headers["x-goog-api-key"] == KEY
    assert KEY not in str(request.url)
    assert body == {
        "systemInstruction": {"parts": [{"text": "Be brief."}]},
        "contents": [{"role": "user", "parts": [{"text": "Eat in Pune"}]}],
        "generationConfig": {"seed": 7},
        "tools": [
            {
                "functionDeclarations": [
                    {
                        "name": "search",
                        "description": "Find restaurants.",
                        "parametersJsonSchema": SCHEMA,
                    }
                ]
            }
        ],
    }


def test_groq_request() -> None:
    request, body = sent(Groq, GROQ_CALL)
    assert str(request.url) == "https://api.groq.com/openai/v1/chat/completions"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert body == {
        "model": "some-model",
        "messages": [
            {"role": "system", "content": "Be brief."},
            {"role": "user", "content": "Eat in Pune"},
        ],
        "seed": 7,
        "tools": [
            {
                "type": "function",
                "function": {
                    "name": "search",
                    "description": "Find restaurants.",
                    "parameters": SCHEMA,
                },
            }
        ],
    }


def test_answer_format_is_passed_on() -> None:
    prompt = Prompt(system="", messages=(UserMessage("?"),), answer=SCHEMA)
    config = sent(Gemini, gemini_text("{}"), prompt)[1]["generationConfig"]
    assert config == {"responseMimeType": "application/json", "responseJsonSchema": SCHEMA}
    wanted = sent(Groq, groq_text("{}"), prompt)[1]["response_format"]["json_schema"]
    assert wanted == {"name": "answer", "strict": True, "schema": SCHEMA}
    with pytest.raises(ValueError, match="cannot combine"):
        Prompt(system="", messages=(), tools=(SEARCH,), answer=SCHEMA)


def test_a_conversation_can_move_between_providers() -> None:
    calls = (ToolCall("a", "search", {"city": "Pune"}), ToolCall("b", "search", {"city": "Goa"}))
    talk = Prompt(
        system="",
        messages=(
            UserMessage("Pune or Goa?"),
            AssistantMessage("Looking.", calls),
            ToolResult("a", "search", "Vada House"),
            ToolResult("b", "search", "Fish Hut"),
        ),
    )
    _, mine, results = sent(Gemini, gemini_text("Goa."), talk)[1]["contents"]
    assert mine["role"] == "model"
    assert mine["parts"][0] == {"text": "Looking."}
    # Groq signs nothing, and Gemini would refuse the first call without a signature.
    assert [part.get("thoughtSignature") for part in mine["parts"][1:]] == [UNSIGNED, None]
    assert results["role"] == "user"
    assert [part["functionResponse"]["id"] for part in results["parts"]] == ["a", "b"]

    _, _, assistant, first, second = sent(Groq, groq_text("Goa."), talk)[1]["messages"]
    assert [json.loads(c["function"]["arguments"])["city"] for c in assistant["tool_calls"]] == [
        "Pune",
        "Goa",
    ]
    assert (first["tool_call_id"], second["tool_call_id"]) == ("a", "b")

    signed = AssistantMessage(tool_calls=(ToolCall("a", "search", {}, "sig"),))
    prompt = Prompt(system="", messages=(UserMessage("?"), signed))
    part = sent(Gemini, gemini_text("ok"), prompt)[1]["contents"][1]["parts"][0]
    assert part["thoughtSignature"] == "sig"


@pytest.mark.parametrize("kind", [Gemini, Groq])
@pytest.mark.parametrize(
    ("status", "error"),
    [
        (429, ProviderBusyError),
        (500, ProviderDownError),
        (503, ProviderDownError),
        (400, ProviderRefusedError),
        (401, ProviderRefusedError),
        (404, ProviderRefusedError),
    ],
)
def test_failures_are_told_apart(kind: Kind, status: int, error: type[ProviderError]) -> None:
    body = {"error": {"message": f"You sent {KEY}"}}
    with pytest.raises(error) as caught:
        ask(kind, lambda _: httpx2.Response(status, json=body))
    assert KEY not in repr(caught.value)


@pytest.mark.parametrize("kind", [Gemini, Groq])
@pytest.mark.parametrize("error", [httpx2.ReadTimeout, httpx2.ConnectError])
def test_no_answer(kind: Kind, error: type[httpx2.TransportError]) -> None:
    def fail(_: httpx2.Request) -> httpx2.Response:
        raise error("nothing")

    with pytest.raises(ProviderUnreachableError):
        ask(kind, fail)


BROKEN: Any = {
    "choices": [
        {
            "message": {
                "tool_calls": [{"id": "c", "function": {"name": "search", "arguments": "{city"}}]
            },
            "finish_reason": "tool_calls",
        }
    ]
}


@pytest.mark.parametrize(
    ("kind", "answer"),
    [
        (Gemini, {"promptFeedback": {"blockReason": "SAFETY"}}),
        (Gemini, {"candidates": [{"finishReason": "MALFORMED_FUNCTION_CALL"}]}),
        (Gemini, gemini_text("half a", "SAFETY")),
        (Gemini, gemini_text("")),
        (Gemini, ["not", "an", "object"]),
        (Groq, {"choices": []}),
        (Groq, groq_text("")),
        (Groq, BROKEN),
        (Groq, {}),
    ],
)
def test_useless_answers(kind: Kind, answer: object) -> None:
    with pytest.raises(BadAnswerError):
        ask(kind, lambda _: httpx2.Response(200, json=answer))


def test_an_answer_that_was_cut_off_says_so() -> None:
    assert ask(Gemini, lambda _: httpx2.Response(200, json=gemini_text("Hi", "MAX_TOKENS"))).cut_off
    assert ask(Groq, lambda _: httpx2.Response(200, json=groq_text("Hi", "length"))).cut_off
