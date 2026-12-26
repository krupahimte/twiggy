"""Let the API's role find a group by its share link, and end groups whose time is up.

Row-level security shows a group to its members only. Someone who opens a link is no member yet,
and the sweeper is nobody. These two functions each allow exactly one thing, so the role itself
needs no more rights.
"""

from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | None = None
depends_on: str | None = None

FUNCTIONS = ("group_by_share_token(text)", "expire_groups()")


def upgrade() -> None:
    op.execute(
        """
        CREATE FUNCTION group_by_share_token(hash text)
        RETURNS TABLE (id uuid, host_user_id uuid)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
            SELECT g.id, g.host_user_id FROM public.group_carts g WHERE g.share_token_hash = hash
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION expire_groups() RETURNS SETOF uuid
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
            UPDATE public.group_carts SET status = 'expired'
            WHERE status = 'open' AND expires_at <= now()
            RETURNING id
        $$
        """
    )
    for function in FUNCTIONS:
        op.execute(f"REVOKE EXECUTE ON FUNCTION {function} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {function} TO app")


def downgrade() -> None:
    for function in FUNCTIONS:
        op.execute(f"DROP FUNCTION {function}")
