"""Voice sessions, and the turns that were spoken in them. Never any sound."""

from dataclasses import asdict
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import Integer, cast, delete, extract, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from twiggy.db import models
from twiggy.db.session import user_session
from twiggy.domain.turn import VoiceTurn
from twiggy_schemas.enums import SessionSource, SttProvider, TtsProvider, VoiceEndReason

KEEP_TURNS = timedelta(days=30)


class VoiceRepo:
    def __init__(self, factory: async_sessionmaker[AsyncSession]) -> None:
        self.factory = factory

    async def start(
        self, user_id: UUID, stt: SttProvider, tts: TtsProvider
    ) -> tuple[UUID, datetime]:
        row = models.VoiceSession(user_id=user_id, stt_provider=stt.value, tts_provider=tts.value)
        async with user_session(self.factory, user_id) as session:
            session.add(row)
            await session.flush()
            await session.refresh(row, ["started_at"])
            return row.id, row.started_at

    async def end(self, user_id: UUID, voice_id: UUID, reason: VoiceEndReason) -> bool:
        """End it, unless that has happened already. False if the user has no such session."""
        mine = (models.VoiceSession.id == voice_id, models.VoiceSession.user_id == user_id)
        lasted = extract("epoch", func.now() - models.VoiceSession.started_at)
        async with user_session(self.factory, user_id) as session:
            if await session.scalar(select(models.VoiceSession.id).where(*mine)) is None:
                return False
            await session.execute(
                update(models.VoiceSession)
                .where(*mine, models.VoiceSession.ended_at.is_(None))
                .values(
                    ended_at=func.now(),
                    duration_sec=cast(lasted, Integer),
                    ended_reason=reason.value,
                )
            )
            return True

    async def add_turn(self, user_id: UUID, turn: VoiceTurn) -> bool:
        """Keep a turn. False if it belongs to no voice session of this user."""
        async with user_session(self.factory, user_id) as session:
            found = await session.scalar(
                update(models.VoiceSession)
                .where(
                    models.VoiceSession.id == turn.voice_session_id,
                    models.VoiceSession.user_id == user_id,
                )
                .values(transcript_turns=models.VoiceSession.transcript_turns + 1)
                .returning(models.VoiceSession.id)
            )
            if found is None:
                return False
            session.add(
                models.SessionLog(
                    **asdict(turn),
                    user_id=user_id,
                    source=SessionSource.VOICE.value,
                    # Every model we use is free so far.
                    cost_usd=0,
                )
            )
            # Nothing else cleans up, so what is too old goes when something new comes.
            await session.execute(
                delete(models.SessionLog).where(
                    models.SessionLog.user_id == user_id,
                    models.SessionLog.created_at < func.now() - KEEP_TURNS,
                )
            )
            return True
