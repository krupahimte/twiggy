"""Turn off row-level security on tokens.

A bearer token has to be looked up to find out who the user is, and the policy needed to know
the user first. The service layer is the only protection for this table.
"""

from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | None = None
depends_on: str | None = None

USER_ID = "NULLIF(current_setting('app.user_id', true), '')::uuid"


def upgrade() -> None:
    op.execute("DROP POLICY tokens_owner ON tokens")
    op.execute("ALTER TABLE tokens DISABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.execute("ALTER TABLE tokens ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tokens_owner ON tokens USING (user_id = {USER_ID})")
