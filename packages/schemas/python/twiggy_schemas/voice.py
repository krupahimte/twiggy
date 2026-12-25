"""Voice sessions and the spoken confirmation check."""

from typing import Literal
from uuid import UUID

from twiggy_schemas.common import FreeText, Model, Request, Timestamp
from twiggy_schemas.enums import SttProvider, VoiceEndReason


class VoiceSessionCreateRequest(Request):
    stt_provider: SttProvider


class VoiceSessionResponse(Model):
    id: UUID
    started_at: Timestamp


class VoiceSessionEndRequest(Request):
    ended_reason: VoiceEndReason


class VoiceConfirmRequest(Request):
    transcript: FreeText
    pending_confirmation_id: UUID


class VoiceConfirmResponse(Model):
    """`reason` is set only when the phrase was not accepted."""

    accepted: bool
    reason: Literal["no_phrase_match"] | None = None
