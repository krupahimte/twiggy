"""Create carts and cart_items."""

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | None = None
depends_on: str | None = None

NOW = sa.text("now()")
NEW_ID = sa.text("gen_random_uuid()")
USER_ID = "NULLIF(current_setting('app.user_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "carts",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=NEW_ID),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("restaurant_id", sa.Uuid(), sa.ForeignKey("restaurants.id", ondelete="SET NULL")),
        sa.Column("status", sa.Text(), nullable=False, server_default="active"),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=NOW),
        sa.CheckConstraint("status IN ('active','ordered','abandoned')", name="carts_status"),
    )
    op.create_index(
        "carts_user_active_key",
        "carts",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )

    op.create_table(
        "cart_items",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=NEW_ID),
        sa.Column(
            "cart_id", sa.Uuid(), sa.ForeignKey("carts.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "dish_id", sa.Uuid(), sa.ForeignKey("dishes.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("quantity", sa.SmallInteger(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=NOW),
        sa.CheckConstraint("quantity BETWEEN 1 AND 50", name="cart_items_quantity"),
        sa.UniqueConstraint("cart_id", "dish_id", name="cart_items_cart_dish_key"),
    )

    for table in ("carts", "cart_items"):
        op.execute(
            f"CREATE TRIGGER {table}_updated_at BEFORE UPDATE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
        )
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY carts_owner ON carts USING (user_id = {USER_ID})")
    op.execute(
        "CREATE POLICY cart_items_owner ON cart_items USING (EXISTS ("
        f"SELECT 1 FROM carts c WHERE c.id = cart_id AND c.user_id = {USER_ID}))"
    )


def downgrade() -> None:
    op.drop_table("cart_items")
    op.drop_table("carts")
