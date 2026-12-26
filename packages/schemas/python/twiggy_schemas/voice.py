"""Voice sessions, the spoken confirmation check and speech to text."""

from typing import Literal
from uuid import UUID

from twiggy_schemas.common import FreeText, Model, Request, Timestamp
from twiggy_schemas.enums import SttProvider, TtsProvider, VoiceEndReason


class VoicePhrasesResponse(Model):
    """What a user may say to confirm an order, to be shown to them."""

    phrases: list[str]


class VoiceSessionCreateRequest(Request):
    stt_provider: SttProvider
    # "none" if the browser cannot speak.
    tts_provider: TtsProvider = TtsProvider.WEB_SPEECH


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


class VoiceTranscriptResponse(Model):
    """What was said. Empty if the recording holds no clear speech."""

    transcript: str
