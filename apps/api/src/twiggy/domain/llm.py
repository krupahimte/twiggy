"""A conversation with a language model, in words that fit every provider."""

from dataclasses import dataclass, field
from typing import ClassVar

from pydantic import JsonValue


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    # JSON Schema of the arguments.
    parameters: dict[str, JsonValue]


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, JsonValue]
    # Gemini signs its calls and wants the signature back. None for other providers.
    signature: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class UserMessage:
    text: str


@dataclass(frozen=True)
class AssistantMessage:
    text: str = ""
    tool_calls: tuple[ToolCall, ...] = ()


@dataclass(frozen=True)
class ToolResult:
    call_id: str
    name: str
    content: str


type Message = UserMessage | AssistantMessage | ToolResult


@dataclass(frozen=True)
class Prompt:
    system: str
    messages: tuple[Message, ...]
    tools: tuple[ToolSpec, ...] = ()
    # JSON Schema the answer must follow. Every property must be required, and no others allowed.
    answer: dict[str, JsonValue] | None = None
    temperature: float | None = None
    seed: int | None = None
    max_tokens: int | None = None

    def __post_init__(self) -> None:
        if self.tools and self.answer:
            raise ValueError("Groq cannot combine tools with a fixed answer format")


@dataclass(frozen=True)
class Completion:
    provider: str
    model: str
    text: str
    tool_calls: tuple[ToolCall, ...]
    # The answer stopped at the length limit, so its end is missing.
    cut_off: bool
    input_tokens: int
    output_tokens: int


class ProviderError(Exception):
    """One provider gave no usable answer. Another one may.

    Holds no text from the provider, because that can repeat the prompt.
    """

    reason: ClassVar[str]


class ProviderBusyError(ProviderError):
    """Too many requests for the plan we have."""

    reason = "rate_limited"


class ProviderDownError(ProviderError):
    """The provider answered with a server error. A second try may work."""

    reason = "server_error"


class DailyCapError(ProviderError):
    """We have asked this provider as often as we allow ourselves in a day."""

    reason = "daily_cap"


class ProviderUnreachableError(ProviderError):
    """No answer, or none in time."""

    reason = "unreachable"


class ProviderRefusedError(ProviderError):
    """The request itself was turned down: a wrong key, a model that is gone, a bad format."""

    reason = "refused"

    def __init__(self, status: int) -> None:
        super().__init__(f"HTTP {status}")


class BadAnswerError(ProviderError):
    """An answer without anything to use, for example because a safety filter removed it."""

    reason = "bad_answer"
