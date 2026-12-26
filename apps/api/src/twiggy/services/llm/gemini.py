"""Google's Gemini models."""

import httpx2
from pydantic import AliasGenerator, ConfigDict, JsonValue, SecretStr
from pydantic.alias_generators import to_camel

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

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
# Gemini refuses a tool call without its signature. Calls made by another provider's model have
# none, and this is Google's value for them.
UNSIGNED = "skip_thought_signature_validator"


class GeminiWire(Wire):
    model_config = ConfigDict(alias_generator=AliasGenerator(validation_alias=to_camel))


class FunctionCall(GeminiWire):
    name: str
    args: dict[str, JsonValue] = {}
    id: str | None = None


class Part(GeminiWire):
    text: str | None = None
    # The model thinking aloud, which is not part of the answer.
    thought: bool = False
    thought_signature: str | None = None
    function_call: FunctionCall | None = None


class Content(GeminiWire):
    parts: list[Part] = []


class Candidate(GeminiWire):
    content: Content = Content()
    finish_reason: str = "STOP"


class Usage(GeminiWire):
    prompt_token_count: int = 0
    candidates_token_count: int = 0
    thoughts_token_count: int = 0


class Answer(GeminiWire):
    # Missing if the prompt was blocked.
    candidates: list[Candidate] = []
    usage_metadata: Usage = Usage()


def _call(call: ToolCall, first: bool) -> JsonValue:
    part: dict[str, JsonValue] = {
        "functionCall": {"id": call.id, "name": call.name, "args": call.arguments}
    }
    # Of several calls at once, Gemini itself signs only the first.
    if signature := call.signature or (UNSIGNED if first else None):
        part["thoughtSignature"] = signature
    return part


def _contents(messages: tuple[Message, ...]) -> list[JsonValue]:
    turns: list[tuple[str, list[JsonValue]]] = []
    after_result = False
    for message in messages:
        match message:
            case UserMessage(text):
                turns.append(("user", [{"text": text}]))
            case AssistantMessage(text, calls):
                parts: list[JsonValue] = [{"text": text}] if text else []
                parts += [_call(call, i == 0) for i, call in enumerate(calls)]
                turns.append(("model", parts))
            case ToolResult(call_id, name, content):
                part: JsonValue = {
                    "functionResponse": {
                        "id": call_id,
                        "name": name,
                        "response": {"result": content},
                    }
                }
                # The results of calls made together must come back together.
                if after_result:
                    turns[-1][1].append(part)
                else:
                    turns.append(("user", [part]))
        after_result = isinstance(message, ToolResult)
    return [{"role": role, "parts": parts} for role, parts in turns]


def _body(prompt: Prompt) -> dict[str, JsonValue]:
    config: dict[str, JsonValue] = {
        "temperature": prompt.temperature,
        "seed": prompt.seed,
        "maxOutputTokens": prompt.max_tokens,
    }
    if prompt.answer:
        config |= {"responseMimeType": "application/json", "responseJsonSchema": prompt.answer}
    body: dict[str, JsonValue] = {
        "systemInstruction": {"parts": [{"text": prompt.system}]},
        "contents": _contents(prompt.messages),
        "generationConfig": {k: v for k, v in config.items() if v is not None},
    }
    if prompt.tools:
        body["tools"] = [
            {
                "functionDeclarations": [
                    {
                        "name": tool.name,
                        "description": tool.description,
                        "parametersJsonSchema": tool.parameters,
                    }
                    for tool in prompt.tools
                ]
            }
        ]
    return body


class Gemini:
    name = "gemini"

    def __init__(self, http: httpx2.AsyncClient, key: SecretStr) -> None:
        self.http = http
        self.key = key

    async def send(self, model: str, prompt: Prompt) -> Completion:
        headers = {"x-goog-api-key": self.key.get_secret_value()}
        answer = await post(self.http, URL.format(model=model), headers, _body(prompt), Answer)
        if not answer.candidates:
            raise BadAnswerError("prompt blocked")
        candidate = answer.candidates[0]
        if candidate.finish_reason not in ("STOP", "MAX_TOKENS"):
            raise BadAnswerError(candidate.finish_reason)
        parts = candidate.content.parts
        text = "".join(part.text for part in parts if part.text and not part.thought)
        calls = tuple(
            ToolCall(call.id or f"call_{i}", call.name, call.args, part.thought_signature)
            for i, part in enumerate(parts)
            if (call := part.function_call)
        )
        cut_off = candidate.finish_reason == "MAX_TOKENS"
        if not (text or calls or cut_off):
            raise BadAnswerError("empty")
        usage = answer.usage_metadata
        return Completion(
            provider=self.name,
            model=model,
            text=text,
            tool_calls=calls,
            cut_off=cut_off,
            input_tokens=usage.prompt_token_count,
            # Thinking is billed like the answer.
            output_tokens=usage.candidates_token_count + usage.thoughts_token_count,
        )
