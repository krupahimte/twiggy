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
from twiggy.services.llm.provider import Wire, post, upload

URL = "https://api.groq.com/openai/v1/chat/completions"
TRANSCRIBE_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
# Whisper invents words for noise, often polite ones, and says itself how sure it is.
NO_SPEECH = 0.6
UNSURE = -1.0


class Segment(Wire):
    text: str
    no_speech_prob: float = 0
    avg_logprob: float = 0


class Transcript(Wire):
    segments: list[Segment] = []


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


class GroqWhisper:
    """Speech to text for browsers that cannot do it themselves."""

    def __init__(self, http: httpx2.AsyncClient, key: SecretStr, model: str) -> None:
        self.http = http
        self.key = key
        self.model = model

    async def transcribe(self, audio: bytes, media_type: str) -> str:
        fields = {
            "model": self.model,
            "response_format": "verbose_json",
            "temperature": "0",
            # Hindi then comes in Latin letters, like the phrases that confirm an order.
            "language": "en",
        }
        headers = {"Authorization": f"Bearer {self.key.get_secret_value()}"}
        # Groq goes by the ending of the name.
        file = (f"speech.{media_type.partition('/')[2]}", audio, media_type)
        found = await upload(self.http, TRANSCRIBE_URL, headers, fields, file, Transcript)
        heard = [
            segment.text.strip()
            for segment in found.segments
            if segment.no_speech_prob < NO_SPEECH and segment.avg_logprob > UNSURE
        ]
        return " ".join(heard)
