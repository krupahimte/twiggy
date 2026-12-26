"""What every provider has in common."""

from typing import Protocol

import httpx2
from pydantic import BaseModel, ConfigDict, JsonValue, ValidationError

from twiggy.domain.llm import (
    BadAnswerError,
    Completion,
    Prompt,
    ProviderBusyError,
    ProviderDownError,
    ProviderRefusedError,
    ProviderUnreachableError,
)

LONGEST_CALL = 10.0


class Provider(Protocol):
    name: str

    async def send(self, model: str, prompt: Prompt) -> Completion:
        """Make one request. Raises a ProviderError if there is no usable answer."""
        ...


class Wire(BaseModel):
    """Part of a provider's answer. Fields we do not use are ignored."""

    model_config = ConfigDict(extra="ignore", frozen=True)


def create_http() -> httpx2.AsyncClient:
    """One client for all calls, so connections are used again."""
    return httpx2.AsyncClient(timeout=LONGEST_CALL)


async def post[W: Wire](
    http: httpx2.AsyncClient,
    url: str,
    headers: dict[str, str],
    body: dict[str, JsonValue],
    answer: type[W],
) -> W:
    try:
        response = await http.post(url, headers=headers, json=body)
    except httpx2.RequestError as exc:
        raise ProviderUnreachableError(type(exc).__name__) from exc
    status = response.status_code
    if status == 429:
        raise ProviderBusyError
    if status >= 500:
        raise ProviderDownError(f"HTTP {status}")
    if status != 200:
        raise ProviderRefusedError(status)
    try:
        return answer.model_validate_json(response.content)
    except ValidationError:
        # Without the cause: it quotes the answer.
        raise BadAnswerError("unexpected format") from None
