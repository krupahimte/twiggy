"""Row-level security, checked as a role that does not own the tables."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncConnection

from tests.helpers import rolled_back
from tests.test_schema import ALICE, BOB, DISH, GROUP, HOST, insert_valid, names, uid

pytestmark = pytest.mark.usefixtures("migrated")

PROTECTED = {
    "profiles", "tokens", "carts", "cart_items", "orders", "order_items", "order_events",
    "confirmations", "memory_embeddings", "session_logs", "voice_sessions",
    "group_carts", "group_participants", "group_cart_items",
}  # fmt: skip
GROUP_TABLES = ("group_carts", "group_participants", "group_cart_items")
GUEST = uid(60)


async def become(conn: AsyncConnection, user: str = "", participant: str = "") -> None:
    await conn.exec_driver_sql("SET LOCAL ROLE twiggy_rls_test")
    await conn.execute(
        text(
            "SELECT set_config('app.user_id', :u, true), set_config('app.participant_id', :p, true)"
        ),
        {"u": user, "p": participant},
    )


async def prepare(conn: AsyncConnection) -> None:
    await insert_valid(conn)
    await conn.exec_driver_sql(
        "INSERT INTO group_participants (id, group_cart_id, guest_name, diet) "
        f"VALUES ('{GUEST}', '{GROUP}', 'Priya', 'nonveg')"
    )
    vector = ",".join(["0.1"] * 768)
    await conn.exec_driver_sql(
        "INSERT INTO memory_embeddings (user_id, summary, embedding) "
        f"VALUES ('{ALICE}', 'usual', '[{vector}]')"
    )
    # The role disappears with the rolled-back transaction.
    await conn.exec_driver_sql("CREATE ROLE twiggy_rls_test")
    await conn.exec_driver_sql(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO twiggy_rls_test"
    )


async def visible(conn: AsyncConnection, tables: set[str] | tuple[str, ...]) -> set[str]:
    return {t for t in tables if await conn.scalar(text(f"SELECT count(*) FROM {t}"))}


def test_user_owned_tables_have_rls() -> None:
    async def work(conn: AsyncConnection) -> set[str]:
        return await names(
            conn,
            "SELECT relname FROM pg_class WHERE relrowsecurity "
            "AND relnamespace = 'public'::regnamespace",
        )

    assert rolled_back(work) == PROTECTED


@pytest.mark.parametrize(("user", "expected"), [(ALICE, PROTECTED), (BOB, set()), ("", set())])
def test_only_the_owner_sees_rows(user: str, expected: set[str]) -> None:
    async def work(conn: AsyncConnection) -> set[str]:
        await prepare(conn)
        await become(conn, user=user)
        return await visible(conn, PROTECTED)

    assert rolled_back(work) == expected


def test_user_cannot_write_a_row_for_someone_else() -> None:
    async def work(conn: AsyncConnection) -> None:
        await prepare(conn)
        await become(conn, user=BOB)
        with pytest.raises(ProgrammingError, match="row-level security"):
            await conn.exec_driver_sql(
                f"INSERT INTO tokens (user_id, label, token_hash) VALUES ('{ALICE}', 'x', 't9')"
            )

    rolled_back(work)


def test_guest_sees_the_group_and_nothing_else() -> None:
    async def work(conn: AsyncConnection) -> set[str]:
        await prepare(conn)
        await become(conn, participant=GUEST)
        return await visible(conn, PROTECTED)

    assert rolled_back(work) == set(GROUP_TABLES)


def test_guest_who_left_loses_the_group() -> None:
    async def work(conn: AsyncConnection) -> set[str]:
        await prepare(conn)
        await conn.exec_driver_sql(
            f"UPDATE group_participants SET left_at = now() WHERE id = '{GUEST}'"
        )
        await become(conn, participant=GUEST)
        return await visible(conn, ("group_carts", "group_cart_items"))

    assert rolled_back(work) == set()


def test_guest_writes_only_their_own_items() -> None:
    insert = (
        "INSERT INTO group_cart_items (group_cart_id, participant_id, dish_id, quantity) "
        "VALUES ('{}', '{}', '{}', 3)"
    )

    async def work(conn: AsyncConnection) -> tuple[int, int, int]:
        await prepare(conn)
        await become(conn, participant=GUEST)
        added = await conn.exec_driver_sql(insert.format(GROUP, GUEST, DISH))
        touched = await conn.exec_driver_sql("UPDATE group_cart_items SET quantity = 5")
        carts = await conn.exec_driver_sql("UPDATE group_carts SET status = 'closed'")
        with pytest.raises(ProgrammingError, match="row-level security"):
            await conn.exec_driver_sql(insert.format(GROUP, HOST, DISH))
        return added.rowcount, touched.rowcount, carts.rowcount

    assert rolled_back(work) == (1, 1, 0)


def test_host_can_edit_and_remove_a_guest_item() -> None:
    async def work(conn: AsyncConnection) -> tuple[int, int]:
        await prepare(conn)
        await conn.exec_driver_sql(
            "INSERT INTO group_cart_items (group_cart_id, participant_id, dish_id, quantity) "
            f"VALUES ('{GROUP}', '{GUEST}', '{DISH}', 1)"
        )
        await become(conn, user=ALICE)
        where = f"WHERE participant_id = '{GUEST}'"
        edited = await conn.exec_driver_sql(f"UPDATE group_cart_items SET is_shared = true {where}")
        removed = await conn.exec_driver_sql(f"DELETE FROM group_cart_items {where}")
        return edited.rowcount, removed.rowcount

    assert rolled_back(work) == (1, 1)
