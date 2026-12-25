"""Align order_events, memory_embeddings, guardrail_logs and session_logs with the spec.

Fails, changing nothing, if existing rows have no honest value in the other layout.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.add_column("order_events", sa.Column("note", sa.Text()))

    op.drop_index("memory_embeddings_user_idx", "memory_embeddings")
    op.create_index(
        "memory_embeddings_user_created_idx",
        "memory_embeddings",
        ["user_id", sa.text("created_at DESC")],
    )

    op.drop_constraint("guardrail_logs_violation_type", "guardrail_logs", type_="check")
    op.execute(
        "UPDATE guardrail_logs SET violation_type = CASE violation_type "
        "WHEN 'restaurant_closed' THEN 'closed_restaurant' ELSE 'other' END "
        "WHERE violation_type IN ('restaurant_closed','restaurant_mismatch')"
    )
    op.create_check_constraint(
        "guardrail_logs_violation_type",
        "guardrail_logs",
        "violation_type IN ('allergen','diet','budget','closed_restaurant','injection',"
        "'rate_limit','group_participant','voice_false_confirm','other')",
    )
    op.alter_column("guardrail_logs", "payload", server_default=None)
    op.create_index(
        "guardrail_logs_violation_created_idx",
        "guardrail_logs",
        ["violation_type", sa.text("created_at DESC")],
    )

    op.drop_constraint("session_logs_turn_index", "session_logs", type_="check")
    op.alter_column("session_logs", "turn_index", type_=sa.SmallInteger())
    op.drop_column("session_logs", "request_id")
    op.alter_column("session_logs", "assistant_message", new_column_name="final_output")
    op.add_column("session_logs", sa.Column("system_prompt", sa.Text(), nullable=False))
    op.add_column("session_logs", sa.Column("tool_definitions", pg.JSONB(), nullable=False))
    op.add_column("session_logs", sa.Column("llm_model", sa.Text(), nullable=False))
    op.add_column("session_logs", sa.Column("llm_params", pg.JSONB(), nullable=False))
    op.add_column("session_logs", sa.Column("cost_usd", sa.Numeric(10, 6), nullable=False))
    op.alter_column("session_logs", "llm_provider", nullable=False, server_default="gemini-flash")
    op.alter_column("session_logs", "latency_ms", nullable=False)


def downgrade() -> None:
    op.alter_column("session_logs", "latency_ms", nullable=True)
    op.alter_column("session_logs", "llm_provider", nullable=True, server_default=None)
    for column in ("cost_usd", "llm_params", "llm_model", "tool_definitions", "system_prompt"):
        op.drop_column("session_logs", column)
    op.alter_column("session_logs", "final_output", new_column_name="assistant_message")
    op.add_column("session_logs", sa.Column("request_id", sa.Text(), nullable=False))
    op.alter_column("session_logs", "turn_index", type_=sa.Integer())
    op.create_check_constraint("session_logs_turn_index", "session_logs", "turn_index >= 0")

    op.drop_index("guardrail_logs_violation_created_idx", "guardrail_logs")
    op.alter_column("guardrail_logs", "payload", server_default="{}")
    op.drop_constraint("guardrail_logs_violation_type", "guardrail_logs", type_="check")
    op.execute(
        "UPDATE guardrail_logs SET violation_type = 'restaurant_closed' "
        "WHERE violation_type = 'closed_restaurant'"
    )
    op.create_check_constraint(
        "guardrail_logs_violation_type",
        "guardrail_logs",
        "violation_type IN ('allergen','diet','budget','injection','restaurant_closed',"
        "'restaurant_mismatch','group_participant','voice_false_confirm')",
    )

    op.drop_index("memory_embeddings_user_created_idx", "memory_embeddings")
    op.create_index("memory_embeddings_user_idx", "memory_embeddings", ["user_id"])

    op.drop_column("order_events", "note")
