"""Ordering by voice: the check of a spoken yes, and speech to text where the browser has none."""

import asyncio
from uuid import UUID

import structlog
from opentelemetry import trace

from twiggy.domain.errors import (
    ConfirmationExpiredError,
    VoiceFallbackUnavailableError,
    VoiceSessionExpiredError,
)
from twiggy.domain.llm import ProviderDownError, ProviderError
from twiggy.domain.turn import VoiceTurn
from twiggy.domain.voice import agrees, mentions
from twiggy.repositories.guardrail_log_repo import GuardrailLogRepo
from twiggy.repositories.llm_usage_repo import LlmUsageRepo
from twiggy.repositories.voice_repo import VoiceRepo
from twiggy.services.confirmation_service import ConfirmationService
from twiggy.services.llm.groq import GroqWhisper
from twiggy.services.llm.provider import LONGEST_CALL
from twiggy.telemetry import metrics
from twiggy_schemas.enums import ViolationType, VoiceEndReason
from twiggy_schemas.voice import (
    VoiceConfirmResponse,
    VoiceSessionCreateRequest,
    VoiceSessionResponse,
)

log = structlog.stdlib.get_logger(__name__)
tracer = trace.get_tracer(__name__)


class VoiceService:
    def __init__(
        self,
        repo: VoiceRepo,
        confirmations: ConfirmationService,
        refusals: GuardrailLogRepo,
        phrases: tuple[str, ...],
        whisper: GroqWhisper | None,
        usage: LlmUsageRepo,
        daily_cap: int,
    ) -> None:
        self.repo = repo
        self.confirmations = confirmations
        self.refusals = refusals
        self.phrases = phrases
        # None if the fallback is turned off.
        self.whisper = whisper
        self.usage = usage
        self.daily_cap = daily_cap

    async def start(self, user_id: UUID, wanted: VoiceSessionCreateRequest) -> VoiceSessionResponse:
        voice_id, started = await self.repo.start(user_id, wanted.stt_provider, wanted.tts_provider)
        metrics.voice_sessions.add(1, {"stt_provider": wanted.stt_provider.value})
        return VoiceSessionResponse(id=voice_id, started_at=started)

    async def end(self, user_id: UUID, voice_id: UUID, reason: VoiceEndReason) -> None:
        if not await self.repo.end(user_id, voice_id, reason):
            raise VoiceSessionExpiredError

    async def confirm(
        self, user_id: UUID, transcript: str, confirmation_id: UUID
    ) -> VoiceConfirmResponse:
        """Decide whether these words agree to that order. Places nothing."""
        if await self.confirmations.ticket(user_id, confirmation_id) is None:
            raise ConfirmationExpiredError
        if agrees(transcript, self.phrases):
            metrics.voice_confirmations.add(1, {"outcome": "accepted"})
            return VoiceConfirmResponse(accepted=True)
        nearly = mentions(transcript, self.phrases)
        metrics.voice_confirmations.add(1, {"outcome": "false_yes" if nearly else "other"})
        if nearly:
            # Without the words: they may be somebody else's, who only happened to be in the room.
            await self.refusals.add(
                user_id,
                structlog.contextvars.get_contextvars().get("request_id", ""),
                "voice_confirm",
                ViolationType.VOICE_FALSE_CONFIRM,
                {"confirmation_id": str(confirmation_id)},
            )
        return VoiceConfirmResponse(accepted=False, reason="no_phrase_match")

    async def add_turn(self, user_id: UUID, turn: VoiceTurn) -> None:
        if not await self.repo.add_turn(user_id, turn):
            raise VoiceSessionExpiredError

    async def transcribe(self, audio: bytes, media_type: str) -> str:
        """Turn a recording into text. It is kept nowhere, neither here nor in a log."""
        if self.whisper is None:
            raise VoiceFallbackUnavailableError
        try:
            async with asyncio.timeout(LONGEST_CALL):
                try:
                    return await self._ask(self.whisper, audio, media_type)
                except ProviderDownError:
                    return await self._ask(self.whisper, audio, media_type)
        except (ProviderError, TimeoutError) as exc:
            reason = exc.reason if isinstance(exc, ProviderError) else "timeout"
            log.warning("stt_failed", reason=reason)
            raise VoiceFallbackUnavailableError from exc

    async def _ask(self, whisper: GroqWhisper, audio: bytes, media_type: str) -> str:
        if await self.usage.take("groq-stt", self.daily_cap) is None:
            log.warning("stt_daily_cap")
            raise VoiceFallbackUnavailableError
        with tracer.start_as_current_span(
            "ext.groq.transcribe",
            kind=trace.SpanKind.CLIENT,
            attributes={"llm.model": whisper.model},
            record_exception=False,
            set_status_on_exception=False,
        ) as span:
            try:
                text = await whisper.transcribe(audio, media_type)
            except ProviderError as exc:
                span.set_attribute("outcome", exc.reason)
                raise
            span.set_attribute("outcome", "ok")
            return text
