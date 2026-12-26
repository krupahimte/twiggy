"""Name the speech-to-text provider that is really used as a fallback."""

from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | None = None
depends_on: str | None = None


def _allow(old: str, new: str) -> None:
    op.drop_constraint("voice_stt", "voice_sessions", type_="check")
    op.execute(f"UPDATE voice_sessions SET stt_provider = '{new}' WHERE stt_provider = '{old}'")
    op.create_check_constraint(
        "voice_stt", "voice_sessions", f"stt_provider IN ('web_speech','{new}')"
    )


def upgrade() -> None:
    _allow("gemini_live", "groq_whisper")


def downgrade() -> None:
    _allow("groq_whisper", "gemini_live")
