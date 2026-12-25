"""Create memory_embeddings, guardrail_logs and session_logs."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg
from sqlalchemy.types import UserDefinedType

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | None = None
depends_on: str | None = None

NOW = sa.text("now()")
NEW_ID = sa.text("gen_random_uuid()")
USER_ID = "NULLIF(current_setting('app.user_id', true), '')::uuid"


class Vector(UserDefinedType[str]):
    cache_ok = True

    def get_col_spec(self, **_: object) -> str:
        return "vector(768)"


def upgrade() -> None:
    op.create_table(
        "memory_embeddings",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=NEW_ID),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("order_id", sa.Uuid(), sa.ForeignKey("orders.id", ondelete="SET NULL")),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=NOW),
    )
    op.create_index("memory_embeddings_user_idx", "memory_embeddings", ["user_id"])
    op.create_index(
        "memory_embeddings_embedding_idx",
        "memory_embeddings",
        ["embedding"],
        postgresql_using="ivfflat",
        postgresql_with={"lists": 100},
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )

    op.create_table(
        "guardrail_logs",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=NEW_ID),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("request_id", sa.Text(), nullable=False),
        sa.Column("tool", sa.Text(), nullable=False),
        sa.Column("payload", pg.JSONB(), nullable=False, server_default="{}"),
        sa.Column("violation_type", sa.Text(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=NOW),
        sa.CheckConstraint(
            "violation_type IN ('allergen','diet','budget','injection','restaurant_closed',"
            "'restaurant_mismatch','group_participant','voice_false_confirm')",
            name="guardrail_logs_violation_type",
        ),
    )
    op.create_index(
        "guardrail_logs_user_created_idx",
        "guardrail_logs",
        ["user_id", sa.text("created_at DESC")],
    )

    op.create_table(
        "session_logs",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=NEW_ID),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("turn_index", sa.Integer(), nullable=False),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("request_id", sa.Text(), nullable=False),
        sa.Column("user_message", sa.Text(), nullable=False),
        sa.Column("assistant_message", sa.Text()),
        sa.Column("tool_calls", pg.JSONB(), nullable=False, server_default="[]"),
        sa.Column("llm_provider", sa.Text()),
        sa.Column("latency_ms", sa.Integer()),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=NOW),
        sa.Column("source", sa.Text(), nullable=False, server_default="text"),
        sa.Column(
            "voice_session_id", sa.Uuid(), sa.ForeignKey("voice_sessions.id", ondelete="SET NULL")
        ),
        sa.Column("group_cart_id", sa.Uuid(), sa.ForeignKey("group_carts.id", ondelete="SET NULL")),
        sa.Column(
            "participant_id",
            sa.Uuid(),
            sa.ForeignKey("group_participants.id", ondelete="SET NULL"),
        ),
        sa.CheckConstraint("turn_index >= 0", name="session_logs_turn_index"),
        sa.CheckConstraint("source IN ('text','voice')", name="session_logs_source"),
    )
    op.create_index("session_logs_session_turn_idx", "session_logs", ["session_id", "turn_index"])
    op.create_index(
        "session_logs_user_created_idx",
        "session_logs",
        ["user_id", sa.text("created_at DESC")],
    )
    op.create_index("session_logs_group_idx", "session_logs", ["group_cart_id"])
    op.create_index("session_logs_voice_idx", "session_logs", ["voice_session_id"])

    for table in ("memory_embeddings", "session_logs"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY {table}_owner ON {table} USING (user_id = {USER_ID})")


def downgrade() -> None:
    op.drop_table("session_logs")
    op.drop_table("guardrail_logs")
    op.drop_table("memory_embeddings")
