"""The role the API connects as can do what it needs and nothing more."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncConnection

from tests.helpers import rolled_back
from tests.test_schema import ALICE, TABLES, insert_valid

pytestmark = pytest.mark.usefixtures("migrated")

READ, ADD, CHANGE, REMOVE = "SELECT", "INSERT", "UPDATE", "DELETE"
LIMITED = {
    "restaurants": {READ},
    "dishes": {READ},
    "guardrail_logs": {ADD},
    "order_events": {READ, ADD},
    "users": {READ, ADD, CHANGE},
    "tokens": {READ, ADD, CHANGE},
}


def test_grants_are_exactly_these() -> None:
    async def work(conn: AsyncConnection) -> dict[str, set[str]]:
        rows = await conn.execute(
            text(
                "SELECT c.relname, a.privilege_type FROM pg_class c, aclexplode(c.relacl) a "
                "WHERE a.grantee = 'app'::regrole AND c.relnamespace = 'public'::regnamespace"
            )
        )
        found: dict[str, set[str]] = {}
        for table, privilege in rows:
            found.setdefault(table, set()).add(privilege)
        return found

    everything = {READ, ADD, CHANGE, REMOVE}
    assert rolled_back(work) == {table: LIMITED.get(table, everything) for table in TABLES}


def test_role_cannot_escape_row_security() -> None:
    async def work(conn: AsyncConnection) -> tuple[bool, int, int]:
        admin = await conn.scalar(
            text(
                "SELECT rolsuper OR rolbypassrls OR rolcreaterole FROM pg_roles WHERE rolname='app'"
            )
        )
        owned = await conn.scalar(
            text("SELECT count(*) FROM pg_class WHERE relowner = 'app'::regrole")
        )
        memberships = await conn.scalar(
            text("SELECT count(*) FROM pg_auth_members WHERE member = 'app'::regrole")
        )
        return bool(admin), owned or 0, memberships or 0

    assert rolled_back(work) == (False, 0, 0)


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE dishes SET price_paise = 1",
        "DELETE FROM restaurants",
        "SELECT payload FROM guardrail_logs",
        "UPDATE order_events SET note = 'x'",
        "DELETE FROM order_events",
        "DELETE FROM users",
        "DELETE FROM tokens",
        "CREATE TABLE extra (id int)",
    ],
)
def test_forbidden_statement_is_refused(statement: str) -> None:
    async def work(conn: AsyncConnection) -> None:
        await conn.exec_driver_sql("SET LOCAL ROLE app")
        with pytest.raises(ProgrammingError, match="permission denied"):
            await conn.exec_driver_sql(statement)

    rolled_back(work)


def test_guardrail_log_can_be_written_without_reading_it_back() -> None:
    async def work(conn: AsyncConnection) -> int:
        await insert_valid(conn)
        await conn.exec_driver_sql("SET LOCAL ROLE app")
        added = await conn.exec_driver_sql(
            "INSERT INTO guardrail_logs (user_id, request_id, tool, violation_type, payload) "
            f"VALUES ('{ALICE}', 'r1', 'add_to_cart', 'allergen', '{{}}')"
        )
        return added.rowcount

    assert rolled_back(work) == 1
