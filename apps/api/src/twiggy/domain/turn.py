"""A finished turn of the chat, as it is kept for playing it again."""

from dataclasses import dataclass
from uuid import UUID

from pydantic import JsonValue


@dataclass(frozen=True)
class VoiceTurn:
    session_id: UUID
    turn_index: int
    voice_session_id: UUID
    user_message: str
    system_prompt: str
    tool_definitions: list[JsonValue]
    llm_model: str
    llm_provider: str
    llm_params: dict[str, JsonValue]
    tool_calls: list[JsonValue]
    final_output: str
    latency_ms: int
