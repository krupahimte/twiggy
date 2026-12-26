"""Models hosted by Groq, which speaks the format of OpenAI."""

import json

import httpx2
from pydantic import Json, JsonValue, SecretStr

from twiggy.domain.llm import (
    AssistantMessage,
    BadAnswerError,
    Completion,
    Message,
    Prompt,
    ToolCall,
    ToolResult,
    UserMessage,
)
from twiggy.services.llm.provider import Wire, post

URL = "https://api.groq.com/openai/v1/chat/completions"


class Function(Wire):
    name: str
    # Sent as a string. Models sometimes write broken JSON, which then counts as a bad answer.
    arguments: Json[dict[str, JsonValue]]


class Call(Wire):
    id: str
    function: Function


class Reply(Wire):
    content: str | None = None
    tool_calls: list[Call] | None = None


class Choice(Wire):
    message: Reply
    finish_reason: str


class Usage(Wire):
    prompt_tokens: int = 0
    completion_tokens: int = 0


class Answer(Wire):
    choices: list[Choice]
    usage: Usage = Usage()


def _message(message: Message) -> JsonValue:
    match message:
        case UserMessage(text):
            return {"role": "user", "content": text}
        case ToolResult(call_id, name, content):
            return {"role": "tool", "tool_call_id": call_id, "name": name, "content": content}
        case AssistantMessage(text, calls):
            said: dict[str, JsonValue] = {"role": "assistant", "content": text or None}
            if calls:
                said["tool_calls"] = [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {"name": call.name, "arguments": json.dumps(call.arguments)},
                    }
                    for call in calls
                ]
            return said


def _body(model: str, prompt: Prompt) -> dict[str, JsonValue]:
    options: dict[str, JsonValue] = {
        "temperature": prompt.temperature,
        "seed": prompt.seed,
        "max_completion_tokens": prompt.max_tokens,
    }
    if prompt.tools:
        options["tools"] = [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters,
                },
            }
            for tool in prompt.tools
        ]
    if prompt.answer:
        options["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": "answer", "strict": True, "schema": prompt.answer},
        }
    messages: list[JsonValue] = [{"role": "system", "content": prompt.system}]
    messages += [_message(message) for message in prompt.messages]
    body: dict[str, JsonValue] = {"model": model, "messages": messages}
    body.update((name, value) for name, value in options.items() if value is not None)
    return body


class Groq:
    name = "groq"

    def __init__(self, http: httpx2.AsyncClient, key: SecretStr) -> None:
        self.http = http
        self.key = key

    async def send(self, model: str, prompt: Prompt) -> Completion:
        headers = {"Authorization": f"Bearer {self.key.get_secret_value()}"}
        answer = await post(self.http, URL, headers, _body(model, prompt), Answer)
        if not answer.choices:
            raise BadAnswerError("empty")
        choice = answer.choices[0]
        text = choice.message.content or ""
        calls = tuple(
            ToolCall(call.id, call.function.name, call.function.arguments)
            for call in choice.message.tool_calls or []
        )
        cut_off = choice.finish_reason == "length"
        if not (text or calls or cut_off):
            raise BadAnswerError("empty")
        return Completion(
            provider=self.name,
            model=model,
            text=text,
            tool_calls=calls,
            cut_off=cut_off,
            input_tokens=answer.usage.prompt_tokens,
            output_tokens=answer.usage.completion_tokens,
        )
