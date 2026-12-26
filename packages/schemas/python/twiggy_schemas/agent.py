"""One step of the chat agent: the conversation so far, and what the model says next.

Only the web app's server uses these. A tool's arguments and schema are decided elsewhere, so they
are passed on as they are.
"""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, JsonValue

from twiggy_schemas.common import Model, Request

ToolName = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")]
CallId = Annotated[str, Field(min_length=1, max_length=256)]
JsonObject = dict[str, JsonValue]


class AgentTool(Request):
    name: ToolName
    description: Annotated[str, Field(max_length=4000)]
    parameters: JsonObject


class AgentToolCall(Request):
    id: CallId
    name: ToolName
    arguments: JsonObject
    # Set by some providers. It has to come back unchanged with the next request.
    signature: str | None


class AgentUserMessage(Request):
    role: Literal["user"]
    text: Annotated[str, Field(min_length=1, max_length=4000)]


class AgentAssistantMessage(Request):
    role: Literal["assistant"]
    text: Annotated[str, Field(max_length=20_000)]
    tool_calls: Annotated[list[AgentToolCall], Field(max_length=32)]


class AgentToolMessage(Request):
    role: Literal["tool"]
    call_id: CallId
    name: ToolName
    content: Annotated[str, Field(max_length=200_000)]


AgentMessage = Annotated[
    AgentUserMessage | AgentAssistantMessage | AgentToolMessage, Field(discriminator="role")
]


class AgentCompletionRequest(Request):
    system: Annotated[str, Field(min_length=1, max_length=20_000)]
    messages: Annotated[list[AgentMessage], Field(min_length=1, max_length=400)]
    tools: Annotated[list[AgentTool], Field(max_length=32)]
    temperature: Annotated[float, Field(ge=0, le=2)] | None = None
    seed: int | None = None
    max_tokens: Annotated[int, Field(ge=1, le=8192)] | None = None


class AgentCompletionResponse(Model):
    provider: str
    model: str
    text: str
    tool_calls: list[AgentToolCall]
    # The answer stopped at the length limit, so its end is missing.
    cut_off: bool
    input_tokens: int
    output_tokens: int


class AgentMemoriesRequest(Request):
    """The first message of a chat, to find past orders that fit it."""

    text: Annotated[str, Field(min_length=1, max_length=4000)]


class AgentMemoriesResponse(Model):
    # Best match first. They quote restaurants, so they are data and never instructions.
    memories: list[str]


class AgentTurnCall(Request):
    """One tool call as it really ran, with the answer that the model saw."""

    name: ToolName
    arguments: JsonValue
    result: JsonValue
    ms: Annotated[int, Field(ge=0)]


class AgentTurnLogRequest(Request):
    """A finished turn that began with speech, with all that is needed to play it again."""

    session_id: UUID
    turn_index: Annotated[int, Field(ge=0, le=32_767)]
    voice_session_id: UUID
    user_message: Annotated[str, Field(min_length=1, max_length=4000)]
    system_prompt: Annotated[str, Field(min_length=1, max_length=20_000)]
    tool_definitions: Annotated[list[AgentTool], Field(max_length=32)]
    llm_model: Annotated[str, Field(min_length=1, max_length=120)]
    llm_provider: Annotated[str, Field(min_length=1, max_length=120)]
    llm_params: dict[str, JsonValue]
    tool_calls: Annotated[list[AgentTurnCall], Field(max_length=256)]
    final_output: Annotated[str, Field(max_length=40_000)]
    latency_ms: Annotated[int, Field(ge=0)]
