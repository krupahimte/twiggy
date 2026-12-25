"""Widen dishes.spice_level from 0-3 to 0-5."""

from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.drop_constraint("dishes_spice_level", "dishes", type_="check")
    op.create_check_constraint("dishes_spice_level", "dishes", "spice_level BETWEEN 0 AND 5")


def downgrade() -> None:
    op.drop_constraint("dishes_spice_level", "dishes", type_="check")
    # Levels 4 and 5 do not fit the old range, so they become 3.
    op.execute("UPDATE dishes SET spice_level = 3 WHERE spice_level > 3")
    op.create_check_constraint("dishes_spice_level", "dishes", "spice_level BETWEEN 0 AND 3")
