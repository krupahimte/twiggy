"""Create users, profiles and tokens."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | None = None
depends_on: str | None = None

NOW = sa.text("now()")
NEW_ID = sa.text("gen_random_uuid()")
# The second argument makes an unset value NULL, so a forgotten setting matches no rows.
USER_ID = "NULLIF(current_setting('app.user_id', true), '')::uuid"


def upgrade() -> None:
    op.execute(
        """
        CREATE FUNCTION set_updated_at() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            NEW.updated_at = now();
            RETURN NEW;
        END
        $$
        """
    )

    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=NEW_ID),
        sa.Column("email", pg.CITEXT(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=NOW),
        sa.Column("deleted_at", sa.TIMESTAMP(timezone=True)),
        sa.CheckConstraint("length(email) BETWEEN 3 AND 320", name="users_email_length"),
    )
    op.create_index(
        "users_email_active_key",
        "users",
        ["email"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )

    op.create_table(
        "profiles",
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("diet", sa.Text(), nullable=False, server_default="nonveg"),
        sa.Column("allergens", pg.ARRAY(sa.Text()), nullable=False, server_default="{}"),
        sa.Column("address_enc", sa.LargeBinary()),
        sa.Column("city", sa.Text(), nullable=False),
        sa.Column("lat", sa.Numeric(9, 6)),
        sa.Column("lng", sa.Numeric(9, 6)),
        sa.Column("default_budget_paise", sa.Integer(), nullable=False, server_default="50000"),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=NOW),
        sa.CheckConstraint("diet IN ('veg','nonveg','jain','eggetarian')", name="profiles_diet"),
        sa.CheckConstraint("default_budget_paise >= 0", name="profiles_budget"),
        sa.CheckConstraint("lat BETWEEN -90 AND 90", name="profiles_lat"),
        sa.CheckConstraint("lng BETWEEN -180 AND 180", name="profiles_lng"),
    )
    op.create_index("profiles_allergens_idx", "profiles", ["allergens"], postgresql_using="gin")

    op.create_table(
        "tokens",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=NEW_ID),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("last_used_at", sa.TIMESTAMP(timezone=True)),
        sa.Column("revoked_at", sa.TIMESTAMP(timezone=True)),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("token_hash", name="tokens_token_hash_key"),
    )
    op.create_index(
        "tokens_user_label_active_key",
        "tokens",
        ["user_id", "label"],
        unique=True,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )

    for table in ("users", "profiles"):
        op.execute(
            f"CREATE TRIGGER {table}_updated_at BEFORE UPDATE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
        )
    for table in ("profiles", "tokens"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY {table}_owner ON {table} USING (user_id = {USER_ID})")


def downgrade() -> None:
    op.drop_table("tokens")
    op.drop_table("profiles")
    op.drop_table("users")
    op.execute("DROP FUNCTION set_updated_at()")
