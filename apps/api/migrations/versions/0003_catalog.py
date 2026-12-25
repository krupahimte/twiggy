"""Create restaurants and dishes with full-text search."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | None = None
depends_on: str | None = None

NEW_ID = sa.text("gen_random_uuid()")
TSV = (
    "setweight(to_tsvector('english', name), 'A') || "
    "setweight(to_tsvector('english', cuisine), 'B') || "
    "setweight(to_tsvector('english', coalesce(description, '')), 'C')"
)


def upgrade() -> None:
    op.create_table(
        "restaurants",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=NEW_ID),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("cuisine", sa.Text(), nullable=False),
        sa.Column("cuisines", pg.ARRAY(sa.Text()), nullable=False, server_default="{}"),
        sa.Column("city", sa.Text(), nullable=False),
        sa.Column("lat", sa.Numeric(9, 6), nullable=False),
        sa.Column("lng", sa.Numeric(9, 6), nullable=False),
        sa.Column("rating", sa.Numeric(2, 1), nullable=False, server_default="0.0"),
        sa.Column("is_open", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("open_hours", pg.JSONB()),
        sa.Column("description", sa.Text()),
        sa.Column("metadata", pg.JSONB(), nullable=False, server_default="{}"),
        sa.Column("tsv", pg.TSVECTOR(), sa.Computed(TSV, persisted=True), nullable=False),
        sa.CheckConstraint("rating BETWEEN 0 AND 5", name="restaurants_rating"),
    )
    op.create_index(
        "restaurants_city_open_rating_idx",
        "restaurants",
        ["city", "is_open", sa.text("rating DESC")],
    )
    op.create_index("restaurants_tsv_idx", "restaurants", ["tsv"], postgresql_using="gin")
    op.create_index("restaurants_cuisines_idx", "restaurants", ["cuisines"], postgresql_using="gin")

    op.create_table(
        "dishes",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=NEW_ID),
        sa.Column(
            "restaurant_id",
            sa.Uuid(),
            sa.ForeignKey("restaurants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("cuisine", sa.Text(), nullable=False),
        sa.Column("is_veg", sa.Boolean(), nullable=False),
        sa.Column("is_jain", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_eggetarian", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("spice_level", sa.SmallInteger(), nullable=False),
        sa.Column("allergens", pg.ARRAY(sa.Text()), nullable=False, server_default="{}"),
        sa.Column("price_paise", sa.Integer(), nullable=False),
        sa.Column("prep_time_min", sa.SmallInteger(), nullable=False),
        sa.Column("rating", sa.Numeric(2, 1), nullable=False, server_default="0.0"),
        sa.Column("is_available", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("tsv", pg.TSVECTOR(), sa.Computed(TSV, persisted=True), nullable=False),
        sa.CheckConstraint("price_paise >= 0", name="dishes_price"),
        sa.CheckConstraint("spice_level BETWEEN 0 AND 3", name="dishes_spice_level"),
        sa.CheckConstraint("prep_time_min BETWEEN 0 AND 240", name="dishes_prep_time"),
        sa.CheckConstraint("rating BETWEEN 0 AND 5", name="dishes_rating"),
        sa.CheckConstraint("NOT (is_jain AND NOT is_veg)", name="dishes_jain_is_veg"),
    )
    op.create_index("dishes_restaurant_available_idx", "dishes", ["restaurant_id", "is_available"])
    op.create_index("dishes_veg_price_idx", "dishes", ["is_veg", "price_paise"])
    op.create_index("dishes_price_idx", "dishes", ["price_paise"])
    op.create_index("dishes_rating_idx", "dishes", [sa.text("rating DESC")])
    op.create_index("dishes_tsv_idx", "dishes", ["tsv"], postgresql_using="gin")
    op.create_index("dishes_allergens_idx", "dishes", ["allergens"], postgresql_using="gin")


def downgrade() -> None:
    op.drop_table("dishes")
    op.drop_table("restaurants")
