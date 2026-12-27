"""One model call for the chat agent, which runs in the web app's server.

Kept out of /api/v1, which the web app passes on for browsers. Whoever could call this freely would
have a language model at our expense, and use up the calls that check orders.
"""

import hmac
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import SecretStr

from twiggy.domain.errors import NotPermittedError
from twiggy.domain.llm import (
    AssistantMessage,
    Message,
    Prompt,
    ToolCall,
    ToolResult,
    ToolSpec,
    UserMessage,
)
from twiggy.domain.turn import VoiceTurn
from twiggy.services.llm_service import LlmService
from twiggy.services.memory_service import MemoryService
from twiggy.services.rate_limit_service import AGENT_PER_USER, MCP_PER_TOKEN
from twiggy.services.voice_service import VoiceService
from twiggy.transport.auth import AuthenticatedUser, token_user
from twiggy.transport.rate_limit import count
from twiggy_schemas.agent import (
    AgentAssistantMessage,
    AgentCompletionRequest,
    AgentCompletionResponse,
    AgentMemoriesRequest,
    AgentMemoriesResponse,
    AgentMessage,
    AgentToolCall,
    AgentTurnLogRequest,
    AgentUserMessage,
)

router = APIRouter(prefix="/internal/agent")


class WebAppOnly:
    """Without a secret, which only local setups may lack, everyone with a token may call."""

    def __init__(self, secret: SecretStr | None) -> None:
        self.secret = secret

    async def __call__(self, request: Request) -> None:
        given = request.headers.get("X-Proxy-Secret", "").encode()
        if self.secret and not hmac.compare_digest(given, self.secret.get_secret_value().encode()):
            raise NotPermittedError


def llm_service(request: Request) -> LlmService:
    service: LlmService = request.app.state.llm_service
    return service


def memory_service(request: Request) -> MemoryService:
    service: MemoryService = request.app.state.memory_service
    return service


async def agent_token(request: Request) -> AuthenticatedUser:
    return await token_user(request, MCP_PER_TOKEN)


async def agent_user(
    request: Request, user: Annotated[AuthenticatedUser, Depends(agent_token)]
) -> AuthenticatedUser:
    # The agent gets a new token for each message, so only the user's own count holds.
    await count(request, request.app.state.rate_limits, AGENT_PER_USER, str(user.id))
    return user


Llm = Annotated[LlmService, Depends(llm_service)]


def _message(message: AgentMessage) -> Message:
    match message:
        case AgentUserMessage():
            return UserMessage(message.text)
        case AgentAssistantMessage():
            calls = (ToolCall(c.id, c.name, c.arguments, c.signature) for c in message.tool_calls)
            return AssistantMessage(message.text, tuple(calls))
        case _:
            return ToolResult(message.call_id, message.name, message.content)


@router.post("/complete", dependencies=[Depends(agent_user)])
async def complete(body: AgentCompletionRequest, llm: Llm) -> AgentCompletionResponse:
    answer = await llm.complete(
        Prompt(
            system=body.system,
            messages=tuple(_message(message) for message in body.messages),
            tools=tuple(ToolSpec(t.name, t.description, t.parameters) for t in body.tools),
            temperature=body.temperature,
            seed=body.seed,
            max_tokens=body.max_tokens,
        )
    )
    return AgentCompletionResponse(
        provider=answer.provider,
        model=answer.model,
        text=answer.text,
        tool_calls=[
            AgentToolCall(id=c.id, name=c.name, arguments=c.arguments, signature=c.signature)
            for c in answer.tool_calls
        ],
        cut_off=answer.cut_off,
        input_tokens=answer.input_tokens,
        output_tokens=answer.output_tokens,
    )


@router.post("/memories")
async def memories(
    body: AgentMemoriesRequest,
    user: Annotated[AuthenticatedUser, Depends(agent_user)],
    memory: Annotated[MemoryService, Depends(memory_service)],
) -> AgentMemoriesResponse:
    return AgentMemoriesResponse(memories=await memory.recall(user.id, body.text))


# Apart from the others, because it exists only with voice mode.
voice_router = APIRouter(prefix="/internal/agent")


def voice_service(request: Request) -> VoiceService:
    service: VoiceService = request.app.state.voice_service
    return service


@voice_router.post("/turns", status_code=204)
async def keep_turn(
    body: AgentTurnLogRequest,
    # Asks no model, so it doesn't use up what the user may ask in a minute.
    user: Annotated[AuthenticatedUser, Depends(agent_token)],
    voice: Annotated[VoiceService, Depends(voice_service)],
) -> None:
    await voice.add_turn(user.id, VoiceTurn(**body.model_dump()))
