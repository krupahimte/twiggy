"""Voice mode. Only for the web page, because it is about what someone just said into it."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from twiggy.domain.errors import RecordingRejectedError
from twiggy.services.rate_limit_service import STT_PER_USER, VOICE_PER_USER
from twiggy.services.voice_service import VoiceService
from twiggy.transport.auth import AuthenticatedUser, CookieUser
from twiggy.transport.rate_limit import count
from twiggy_schemas.voice import (
    VoiceConfirmRequest,
    VoiceConfirmResponse,
    VoicePhrasesResponse,
    VoiceSessionCreateRequest,
    VoiceSessionEndRequest,
    VoiceSessionResponse,
    VoiceTranscriptResponse,
)

router = APIRouter(prefix="/voice")

# About half a minute in the formats that browsers record, and more than one request needs.
LARGEST_RECORDING = 600_000
FORMATS = {"audio/webm", "audio/ogg", "audio/mp4", "audio/wav"}


def voice_service(request: Request) -> VoiceService:
    service: VoiceService = request.app.state.voice_service
    return service


async def counted(request: Request, user: CookieUser) -> AuthenticatedUser:
    await count(request, request.app.state.rate_limits, VOICE_PER_USER, str(user.id))
    return user


Voice = Annotated[VoiceService, Depends(voice_service)]
Speaker = Annotated[AuthenticatedUser, Depends(counted)]


@router.get("/phrases")
async def phrases(_: CookieUser, voice: Voice) -> VoicePhrasesResponse:
    return VoicePhrasesResponse(phrases=list(voice.phrases))


@router.post("/sessions", status_code=201)
async def start(
    body: VoiceSessionCreateRequest, user: Speaker, voice: Voice
) -> VoiceSessionResponse:
    return await voice.start(user.id, body)


@router.post("/sessions/{voice_id}/end", status_code=204)
async def end(voice_id: UUID, body: VoiceSessionEndRequest, user: Speaker, voice: Voice) -> None:
    await voice.end(user.id, voice_id, body.ended_reason)


@router.post("/confirm")
async def confirm(body: VoiceConfirmRequest, user: Speaker, voice: Voice) -> VoiceConfirmResponse:
    return await voice.confirm(user.id, body.transcript, body.pending_confirmation_id)


async def recording(request: Request) -> bytes:
    """Read the body, but stop as soon as it is too long."""
    audio = bytearray()
    async for chunk in request.stream():
        audio += chunk
        if len(audio) > LARGEST_RECORDING:
            raise RecordingRejectedError
    if not audio:
        raise RecordingRejectedError
    return bytes(audio)


@router.post("/stt-fallback")
async def transcribe(request: Request, user: CookieUser, voice: Voice) -> VoiceTranscriptResponse:
    # Such as "audio/webm;codecs=opus".
    media_type = request.headers.get("Content-Type", "").partition(";")[0].strip().lower()
    if media_type not in FORMATS:
        raise RecordingRejectedError
    await count(request, request.app.state.rate_limits, STT_PER_USER, str(user.id))
    return VoiceTranscriptResponse(
        transcript=await voice.transcribe(await recording(request), media_type)
    )
