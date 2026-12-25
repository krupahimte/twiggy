"""Create voice_sessions and add voice preferences to profiles."""

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | None = None
depends_on: str | None = None

NOW = sa.text("now()")
NEW_ID = sa.text("gen_random_uuid()")
USER_ID = "NULLIF(current_setting('app.user_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "voice_sessions",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=NEW_ID),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("started_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=NOW),
        sa.Column("ended_at", sa.TIMESTAMP(timezone=True)),
        sa.Column("duration_sec", sa.Integer()),
        sa.Column("stt_provider", sa.Text(), nullable=False),
        sa.Column("tts_provider", sa.Text(), nullable=False),
        sa.Column("transcript_turns", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("ended_reason", sa.Text()),
        sa.CheckConstraint("stt_provider IN ('web_speech','gemini_live')", name="voice_stt"),
        sa.CheckConstraint("tts_provider IN ('web_speech','none')", name="voice_tts"),
        sa.CheckConstraint(
            "ended_reason IN ('user_exit','timeout','error','switched_to_text')",
            name="voice_ended_reason",
        ),
    )
    op.create_index(
        "voice_sessions_user_started_idx",
        "voice_sessions",
        ["user_id", sa.text("started_at DESC")],
    )
    op.execute("ALTER TABLE voice_sessions ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY voice_sessions_owner ON voice_sessions USING (user_id = {USER_ID})")

    op.add_column(
        "profiles",
        sa.Column("voice_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column(
        "profiles", sa.Column("voice_choice", sa.Text(), nullable=False, server_default="default")
    )
    op.create_check_constraint(
        "profiles_voice_choice", "profiles", "voice_choice IN ('default','female','male')"
    )


def downgrade() -> None:
    op.drop_column("profiles", "voice_choice")
    op.drop_column("profiles", "voice_enabled")
    op.drop_table("voice_sessions")
