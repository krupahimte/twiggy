"""Create confirmations, orders, order_items and order_events."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | None = None
depends_on: str | None = None

NOW = sa.text("now()")
NEW_ID = sa.text("gen_random_uuid()")
USER_ID = "NULLIF(current_setting('app.user_id', true), '')::uuid"
ORDER_STATUS = (
    "status IN ('PLACED','ACCEPTED','PREPARING','OUT_FOR_DELIVERY','DELIVERED','CANCELLED')"
)


def upgrade() -> None:
    # group_id has no foreign key yet: group_carts is created in the next revision.
    op.create_table(
        "confirmations",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=NEW_ID),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("cart_snapshot", pg.JSONB(), nullable=False),
        sa.Column("group_id", sa.Uuid()),
        sa.Column("expires_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.TIMESTAMP(timezone=True)),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=NOW),
        sa.CheckConstraint("scope IN ('solo','group')", name="confirmations_scope"),
        sa.CheckConstraint("expires_at > created_at", name="confirmations_expiry"),
        sa.CheckConstraint(
            "(scope = 'solo' AND group_id IS NULL) OR (scope = 'group' AND group_id IS NOT NULL)",
            name="confirmations_scope_group",
        ),
    )
    op.create_index(
        "confirmations_user_created_idx",
        "confirmations",
        ["user_id", sa.text("created_at DESC")],
    )
    op.create_index(
        "confirmations_unconsumed_expiry_idx",
        "confirmations",
        ["expires_at"],
        postgresql_where=sa.text("consumed_at IS NULL"),
    )

    op.create_table(
        "orders",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=NEW_ID),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column(
            "restaurant_id",
            sa.Uuid(),
            sa.ForeignKey("restaurants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("total_paise", sa.Integer(), nullable=False),
        sa.Column(
            "confirmation_id",
            sa.Uuid(),
            sa.ForeignKey("confirmations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("placed_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=NOW),
        sa.Column("accepted_at", sa.TIMESTAMP(timezone=True)),
        sa.Column("delivered_at", sa.TIMESTAMP(timezone=True)),
        sa.Column("cancelled_at", sa.TIMESTAMP(timezone=True)),
        sa.Column("cancel_reason", sa.Text()),
        sa.Column("delivery_address_enc", sa.LargeBinary(), nullable=False),
        sa.Column("eta_minutes", sa.SmallInteger(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False, server_default="solo"),
        sa.Column("group_id", sa.Uuid()),
        sa.Column("group_metadata", pg.JSONB()),
        sa.Column("metadata", pg.JSONB(), nullable=False, server_default="{}"),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("confirmation_id", name="orders_confirmation_id_key"),
        sa.CheckConstraint(ORDER_STATUS, name="orders_status"),
        sa.CheckConstraint(
            "source IN ('solo','group','voice','voice_group')", name="orders_source"
        ),
        sa.CheckConstraint(
            "(source IN ('group','voice_group')) = (group_id IS NOT NULL)",
            name="orders_source_group",
        ),
    )
    op.create_index("orders_user_placed_idx", "orders", ["user_id", sa.text("placed_at DESC")])

    op.create_table(
        "order_items",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=NEW_ID),
        sa.Column(
            "order_id", sa.Uuid(), sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "dish_id", sa.Uuid(), sa.ForeignKey("dishes.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("dish_name", sa.Text(), nullable=False),
        sa.Column("quantity", sa.SmallInteger(), nullable=False),
        sa.Column("price_paise_at_order", sa.Integer(), nullable=False),
        sa.CheckConstraint("quantity BETWEEN 1 AND 50", name="order_items_quantity"),
        sa.CheckConstraint("price_paise_at_order >= 0", name="order_items_price"),
    )
    op.create_index("order_items_order_idx", "order_items", ["order_id"])

    op.create_table(
        "order_events",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=NEW_ID),
        sa.Column(
            "order_id", sa.Uuid(), sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=NOW),
        sa.CheckConstraint(ORDER_STATUS, name="order_events_status"),
    )
    op.create_index("order_events_order_at_idx", "order_events", ["order_id", "at"])

    op.execute(
        "CREATE TRIGGER orders_updated_at BEFORE UPDATE ON orders "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    for table in ("confirmations", "orders"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY {table}_owner ON {table} USING (user_id = {USER_ID})")
    for table in ("order_items", "order_events"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_owner ON {table} USING (EXISTS ("
            f"SELECT 1 FROM orders o WHERE o.id = order_id AND o.user_id = {USER_ID}))"
        )


def downgrade() -> None:
    op.drop_table("order_events")
    op.drop_table("order_items")
    op.drop_table("orders")
    op.drop_table("confirmations")
