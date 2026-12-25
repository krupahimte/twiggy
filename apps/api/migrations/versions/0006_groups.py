"""Create group_carts, group_participants and group_cart_items."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | None = None
depends_on: str | None = None

NOW = sa.text("now()")
NEW_ID = sa.text("gen_random_uuid()")
USER_ID = "NULLIF(current_setting('app.user_id', true), '')::uuid"
PARTICIPANT_ID = "NULLIF(current_setting('app.participant_id', true), '')::uuid"

IS_HOST = (
    "EXISTS (SELECT 1 FROM group_carts g "
    f"WHERE g.id = group_cart_id AND g.host_user_id = {USER_ID})"
)
IS_SELF = f"(user_id = {USER_ID} OR id = {PARTICIPANT_ID})"
OWNS_ITEM = (
    "EXISTS (SELECT 1 FROM group_participants p "
    "WHERE p.id = participant_id AND p.group_cart_id = group_cart_items.group_cart_id "
    f"AND p.left_at IS NULL AND (p.user_id = {USER_ID} OR p.id = {PARTICIPANT_ID}))"
)


def upgrade() -> None:
    op.create_table(
        "group_carts",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=NEW_ID),
        sa.Column(
            "host_user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "restaurant_id",
            sa.Uuid(),
            sa.ForeignKey("restaurants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("share_token_hash", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="open"),
        sa.Column("max_participants", sa.SmallInteger(), nullable=False, server_default="10"),
        sa.Column(
            "expires_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now() + interval '90 minutes'"),
        ),
        sa.Column("closed_at", sa.TIMESTAMP(timezone=True)),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("share_token_hash", name="group_carts_share_token_hash_key"),
        sa.CheckConstraint(
            "status IN ('open','closed','expired','ordered')", name="group_carts_status"
        ),
        sa.CheckConstraint(
            "max_participants BETWEEN 2 AND 10", name="group_carts_max_participants"
        ),
    )
    op.create_index(
        "group_carts_host_created_idx",
        "group_carts",
        ["host_user_id", sa.text("created_at DESC")],
    )
    op.create_index(
        "group_carts_open_expiry_idx",
        "group_carts",
        ["expires_at"],
        postgresql_where=sa.text("status = 'open'"),
    )

    op.create_table(
        "group_participants",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=NEW_ID),
        sa.Column(
            "group_cart_id",
            sa.Uuid(),
            sa.ForeignKey("group_carts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("guest_name", sa.Text()),
        sa.Column("diet", sa.Text(), nullable=False),
        sa.Column("allergens", pg.ARRAY(sa.Text()), nullable=False, server_default="{}"),
        sa.Column("is_host", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "share_allergens_with_host", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
        sa.Column("joined_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=NOW),
        sa.Column("left_at", sa.TIMESTAMP(timezone=True)),
        sa.CheckConstraint(
            "user_id IS NOT NULL OR guest_name IS NOT NULL", name="group_participants_identity"
        ),
        sa.CheckConstraint(
            "diet IN ('veg','nonveg','jain','eggetarian')", name="group_participants_diet"
        ),
    )
    op.create_index("group_participants_group_idx", "group_participants", ["group_cart_id"])
    op.create_index(
        "group_participants_group_user_key",
        "group_participants",
        ["group_cart_id", "user_id"],
        unique=True,
        postgresql_where=sa.text("user_id IS NOT NULL"),
    )
    op.create_index(
        "group_participants_host_key",
        "group_participants",
        ["group_cart_id"],
        unique=True,
        postgresql_where=sa.text("is_host"),
    )
    op.create_index(
        "group_participants_allergens_idx",
        "group_participants",
        ["allergens"],
        postgresql_using="gin",
    )

    op.create_table(
        "group_cart_items",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=NEW_ID),
        sa.Column(
            "group_cart_id",
            sa.Uuid(),
            sa.ForeignKey("group_carts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "participant_id",
            sa.Uuid(),
            sa.ForeignKey("group_participants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "dish_id", sa.Uuid(), sa.ForeignKey("dishes.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("quantity", sa.SmallInteger(), nullable=False),
        sa.Column("is_shared", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=NOW),
        sa.CheckConstraint("quantity BETWEEN 1 AND 50", name="group_cart_items_quantity"),
        sa.UniqueConstraint(
            "group_cart_id",
            "participant_id",
            "dish_id",
            name="group_cart_items_participant_dish_key",
        ),
    )
    op.create_index("group_cart_items_group_idx", "group_cart_items", ["group_cart_id"])
    op.create_index("group_cart_items_participant_idx", "group_cart_items", ["participant_id"])

    for table in ("confirmations", "orders"):
        op.create_foreign_key(
            f"{table}_group_id_fkey",
            table,
            "group_carts",
            ["group_id"],
            ["id"],
            ondelete="RESTRICT",
        )

    for table in ("group_carts", "group_cart_items"):
        op.execute(
            f"CREATE TRIGGER {table}_updated_at BEFORE UPDATE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
        )
    for table in ("group_carts", "group_participants", "group_cart_items"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")

    # Runs as the table owner, which skips RLS. A policy on group_participants that
    # queried group_participants directly would recurse forever.
    op.execute(
        f"""
        CREATE FUNCTION in_group(gid uuid) RETURNS boolean
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
            SELECT EXISTS (
                SELECT 1 FROM public.group_participants p
                WHERE p.group_cart_id = gid AND p.left_at IS NULL
                  AND (p.user_id = {USER_ID} OR p.id = {PARTICIPANT_ID})
            )
        $$
        """
    )
    op.execute(f"CREATE POLICY group_carts_host ON group_carts USING (host_user_id = {USER_ID})")
    op.execute("CREATE POLICY group_carts_member ON group_carts FOR SELECT USING (in_group(id))")

    op.execute(f"CREATE POLICY group_participants_self ON group_participants USING ({IS_SELF})")
    op.execute(
        "CREATE POLICY group_participants_member ON group_participants "
        f"FOR SELECT USING (in_group(group_cart_id) OR {IS_HOST})"
    )

    op.execute(f"CREATE POLICY group_cart_items_owner ON group_cart_items USING ({OWNS_ITEM})")
    op.execute(
        "CREATE POLICY group_cart_items_member ON group_cart_items "
        f"FOR SELECT USING (in_group(group_cart_id) OR {IS_HOST})"
    )
    op.execute(
        f"CREATE POLICY group_cart_items_host_edit ON group_cart_items FOR UPDATE USING ({IS_HOST})"
    )
    op.execute(
        "CREATE POLICY group_cart_items_host_remove ON group_cart_items "
        f"FOR DELETE USING ({IS_HOST})"
    )


def downgrade() -> None:
    for table in ("orders", "confirmations"):
        op.drop_constraint(f"{table}_group_id_fkey", table, type_="foreignkey")
    op.drop_table("group_cart_items")
    # Each of these two tables has a policy that depends on the other or on in_group().
    op.execute("DROP POLICY group_participants_member ON group_participants")
    op.execute("DROP POLICY group_carts_member ON group_carts")
    op.execute("DROP FUNCTION in_group(uuid)")
    op.drop_table("group_participants")
    op.drop_table("group_carts")
