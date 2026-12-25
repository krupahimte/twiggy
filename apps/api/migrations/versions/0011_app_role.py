"""Create the limited role the API connects as.

It owns no tables, because a table's owner skips row-level security.
"""

from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | None = None
depends_on: str | None = None

GRANTS = {
    "SELECT": ("restaurants", "dishes"),
    "INSERT": ("guardrail_logs",),
    "SELECT, INSERT": ("order_events",),
    # Users are soft-deleted and tokens are revoked, so neither is ever removed.
    "SELECT, INSERT, UPDATE": ("users", "tokens"),
    "SELECT, INSERT, UPDATE, DELETE": (
        "profiles",
        "carts",
        "cart_items",
        "confirmations",
        "orders",
        "order_items",
        "group_carts",
        "group_participants",
        "group_cart_items",
        "voice_sessions",
        "memory_embeddings",
        "session_logs",
    ),
}


def upgrade() -> None:
    # Roles belong to the whole server, so another database may have created this one already.
    # The login and password are set by hand, which keeps them out of the repository.
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'app') THEN
                CREATE ROLE app NOLOGIN;
            ELSIF EXISTS (
                SELECT FROM pg_roles r
                WHERE r.rolname = 'app' AND (
                    r.rolsuper OR r.rolbypassrls OR r.rolcreaterole
                    OR EXISTS (SELECT FROM pg_auth_members m WHERE m.member = r.oid)
                )
            ) THEN
                RAISE EXCEPTION 'role "app" has admin rights; drop it and run this again';
            END IF;
        END
        $$
        """
    )
    op.execute("GRANT USAGE ON SCHEMA public TO app")
    for privileges, tables in GRANTS.items():
        op.execute(f"GRANT {privileges} ON {', '.join(tables)} TO app")


def downgrade() -> None:
    # The role stays, because another database on the server may still use it.
    for privileges, tables in GRANTS.items():
        op.execute(f"REVOKE {privileges} ON {', '.join(tables)} FROM app")
    op.execute("REVOKE USAGE ON SCHEMA public FROM app")
