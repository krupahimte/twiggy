"""Row-level security, checked as the role the API connects as."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncConnection

from tests.helpers import rolled_back
from tests.test_schema import (
    ALICE,
    BOB,
    CART,
    DISH,
    GROUP,
    HOST,
    ORDER,
    SPOT,
    insert_valid,
    names,
    uid,
)

pytestmark = pytest.mark.usefixtures("migrated")

PROTECTED = {
    "profiles", "carts", "cart_items", "orders", "order_items", "order_events",
    "confirmations", "memory_embeddings", "session_logs", "voice_sessions",
    "group_carts", "group_participants", "group_cart_items",
}  # fmt: skip
GROUP_TABLES = ("group_carts", "group_participants", "group_cart_items")
GUEST = uid(60)


async def become(conn: AsyncConnection, user: str = "", participant: str = "") -> None:
    await conn.exec_driver_sql("SET LOCAL ROLE app")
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
                "INSERT INTO voice_sessions (user_id, stt_provider, tts_provider) "
                f"VALUES ('{ALICE}', 'web_speech', 'none')"
            )

    rolled_back(work)


def test_token_is_found_by_hash_before_the_user_is_known() -> None:
    async def work(conn: AsyncConnection) -> str:
        await prepare(conn)
        await become(conn)
        return str(await conn.scalar(text("SELECT user_id FROM tokens WHERE token_hash = 't1'")))

    assert rolled_back(work) == ALICE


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


def test_a_user_cannot_change_or_remove_the_rows_of_another() -> None:
    # Order events can only be added, whoever owns them.
    tables = sorted(PROTECTED - {"order_events"})

    async def touched(conn: AsyncConnection, verb: str) -> set[str]:
        found = set()
        for table in tables:
            key = "user_id" if table == "profiles" else "id"
            change = (
                f"UPDATE {table} SET {key} = {key}" if verb == "UPDATE" else f"DELETE FROM {table}"
            )
            if (await conn.exec_driver_sql(change)).rowcount:
                found.add(table)
        return found

    async def work(conn: AsyncConnection) -> None:
        await prepare(conn)
        await become(conn, user=BOB)
        assert await touched(conn, "UPDATE") == set()
        assert await touched(conn, "DELETE") == set()
        # The same statements work for the owner, and nothing was lost.
        await become(conn, user=ALICE)
        assert await touched(conn, "UPDATE") == set(tables)
        assert await visible(conn, PROTECTED) == PROTECTED

    rolled_back(work)


@pytest.mark.parametrize(
    "statement",
    [
        f"INSERT INTO carts (user_id) VALUES ('{ALICE}')",
        f"INSERT INTO cart_items (cart_id, dish_id, quantity) VALUES ('{CART}', '{DISH}', 1)",
        "INSERT INTO confirmations (user_id, scope, cart_snapshot, expires_at) "
        f"VALUES ('{ALICE}', 'solo', '{{}}', now() + interval '1 minute')",
        "INSERT INTO order_items (order_id, dish_id, dish_name, quantity, price_paise_at_order) "
        f"VALUES ('{ORDER}', '{DISH}', 'Noodles', 1, 1)",
        f"INSERT INTO order_events (order_id, status) VALUES ('{ORDER}', 'CANCELLED')",
        "INSERT INTO group_carts (host_user_id, restaurant_id, share_token_hash) "
        f"VALUES ('{ALICE}', '{SPOT}', 's2')",
        # Bob's own rows, handed to Alice.
        f"UPDATE profiles SET user_id = '{ALICE}'",
        f"UPDATE carts SET user_id = '{ALICE}'",
        f"UPDATE cart_items SET cart_id = '{CART}'",
    ],
)
def test_a_user_cannot_plant_a_row_on_another(statement: str) -> None:
    async def work(conn: AsyncConnection) -> None:
        await prepare(conn)
        await become(conn, user=BOB)
        mine = uid(61)
        await conn.exec_driver_sql(f"INSERT INTO profiles (user_id, city) VALUES ('{BOB}', 'Goa')")
        await conn.exec_driver_sql(f"INSERT INTO carts (id, user_id) VALUES ('{mine}', '{BOB}')")
        await conn.exec_driver_sql(
            f"INSERT INTO cart_items (cart_id, dish_id, quantity) VALUES ('{mine}', '{DISH}', 1)"
        )
        # With an order of his own too, or a rule that accepts anyone who has one would pass.
        await conn.exec_driver_sql(
            "INSERT INTO confirmations (id, user_id, scope, cart_snapshot, expires_at) "
            f"VALUES ('{mine}', '{BOB}', 'solo', '{{}}', now() + interval '1 minute')"
        )
        await conn.exec_driver_sql(
            "INSERT INTO orders (user_id, restaurant_id, status, total_paise, confirmation_id, "
            f"delivery_address_enc, eta_minutes) VALUES ('{BOB}', '{SPOT}', 'PLACED', 1, "
            f"'{mine}', 'x', 20)"
        )
        with pytest.raises(ProgrammingError, match="row-level security"):
            await conn.exec_driver_sql(statement)

    rolled_back(work)
