import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import CheckConstraint, Connection, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection

from tests.conftest import Migrate
from tests.helpers import rolled_back
from twiggy.db.models import Base

TABLES = {
    "users", "profiles", "tokens", "restaurants", "dishes", "carts", "cart_items",
    "confirmations", "orders", "order_items", "order_events", "group_carts",
    "group_participants", "group_cart_items", "voice_sessions", "memory_embeddings",
    "guardrail_logs", "session_logs",
}  # fmt: skip


def uid(n: int) -> str:
    return f"00000000-0000-0000-0000-{n:012d}"


ALICE, BOB, SPOT, DISH, CART, SOLO, ORDER, GROUP, HOST = (uid(n) for n in range(1, 10))

# One valid row per table. Each bad statement below breaks exactly one rule.
VALID = f"""
INSERT INTO users (id, email, password_hash) VALUES ('{ALICE}', 'a@x.in', 'h'), ('{BOB}', 'b@x.in', 'h');
INSERT INTO profiles (user_id, city) VALUES ('{ALICE}', 'Pune');
INSERT INTO tokens (user_id, label, token_hash) VALUES ('{ALICE}', 'cli', 't1');
INSERT INTO restaurants (id, name, cuisine, city, lat, lng) VALUES ('{SPOT}', 'Spot', 'Chinese', 'Pune', 18, 73);
INSERT INTO dishes (id, restaurant_id, name, cuisine, is_veg, spice_level, price_paise, prep_time_min)
    VALUES ('{DISH}', '{SPOT}', 'Noodles', 'Chinese', false, 1, 100, 10);
INSERT INTO carts (id, user_id) VALUES ('{CART}', '{ALICE}');
INSERT INTO cart_items (cart_id, dish_id, quantity) VALUES ('{CART}', '{DISH}', 1);
INSERT INTO confirmations (id, user_id, scope, cart_snapshot, expires_at)
    VALUES ('{SOLO}', '{ALICE}', 'solo', '{{}}', now() + interval '2 minutes');
INSERT INTO orders (id, user_id, restaurant_id, status, total_paise, confirmation_id, delivery_address_enc, eta_minutes)
    VALUES ('{ORDER}', '{ALICE}', '{SPOT}', 'PLACED', 100, '{SOLO}', 'x', 20);
INSERT INTO order_items (order_id, dish_id, dish_name, quantity, price_paise_at_order)
    VALUES ('{ORDER}', '{DISH}', 'Noodles', 1, 100);
INSERT INTO order_events (order_id, status) VALUES ('{ORDER}', 'PLACED');
INSERT INTO group_carts (id, host_user_id, restaurant_id, share_token_hash) VALUES ('{GROUP}', '{ALICE}', '{SPOT}', 's1');
INSERT INTO group_participants (id, group_cart_id, user_id, diet, is_host) VALUES ('{HOST}', '{GROUP}', '{ALICE}', 'veg', true);
INSERT INTO group_cart_items (group_cart_id, participant_id, dish_id, quantity) VALUES ('{GROUP}', '{HOST}', '{DISH}', 1);
INSERT INTO voice_sessions (user_id, stt_provider, tts_provider) VALUES ('{ALICE}', 'web_speech', 'none');
INSERT INTO guardrail_logs (request_id, tool, violation_type, payload) VALUES ('r', 'add_to_cart', 'diet', '{{}}');
INSERT INTO session_logs (user_id, session_id, turn_index, user_message, system_prompt, tool_definitions, llm_model, llm_params, latency_ms, cost_usd)
    VALUES ('{ALICE}', '{uid(50)}', 0, 'hi', 'p', '[]', 'gemini-2.0-flash', '{{}}', 5, 0);
"""  # noqa: E501

BAD_ROWS = {
    "users_email_length": "UPDATE users SET email = 'ab'",
    "profiles_diet": "UPDATE profiles SET diet = 'vegan'",
    "profiles_budget": "UPDATE profiles SET default_budget_paise = -1",
    "profiles_lat": "UPDATE profiles SET lat = 91",
    "profiles_lng": "UPDATE profiles SET lng = 181",
    "profiles_voice_choice": "UPDATE profiles SET voice_choice = 'robot'",
    "restaurants_rating": "UPDATE restaurants SET rating = 5.1",
    "dishes_price": "UPDATE dishes SET price_paise = -1",
    "dishes_spice_level": "UPDATE dishes SET spice_level = 6",
    "dishes_prep_time": "UPDATE dishes SET prep_time_min = 241",
    "dishes_rating": "UPDATE dishes SET rating = 5.1",
    "dishes_jain_is_veg": "UPDATE dishes SET is_jain = true",
    "carts_status": "UPDATE carts SET status = 'open'",
    "cart_items_quantity": "UPDATE cart_items SET quantity = 51",
    "confirmations_scope": f"UPDATE confirmations SET scope = 'both', group_id = '{GROUP}'",
    "confirmations_expiry": "UPDATE confirmations SET expires_at = created_at",
    "confirmations_scope_group": "UPDATE confirmations SET scope = 'group'",
    "orders_status": "UPDATE orders SET status = 'placed'",
    "orders_source": "UPDATE orders SET source = 'web'",
    "orders_source_group": "UPDATE orders SET source = 'group'",
    "order_items_quantity": "UPDATE order_items SET quantity = 0",
    "order_items_price": "UPDATE order_items SET price_paise_at_order = -1",
    "order_events_status": "UPDATE order_events SET status = 'LOST'",
    "group_carts_status": "UPDATE group_carts SET status = 'done'",
    "group_carts_max_participants": "UPDATE group_carts SET max_participants = 11",
    "group_participants_identity": "UPDATE group_participants SET user_id = NULL",
    "group_participants_diet": "UPDATE group_participants SET diet = 'vegan'",
    "group_cart_items_quantity": "UPDATE group_cart_items SET quantity = 0",
    "voice_stt": "UPDATE voice_sessions SET stt_provider = 'whisper'",
    "voice_tts": "UPDATE voice_sessions SET tts_provider = 'other'",
    "voice_ended_reason": "UPDATE voice_sessions SET ended_reason = 'bored'",
    "guardrail_logs_violation_type": "UPDATE guardrail_logs SET violation_type = 'spam'",
    "session_logs_source": "UPDATE session_logs SET source = 'sms'",
    "users_email_active_key": "INSERT INTO users (email, password_hash) VALUES ('A@X.IN', 'h')",
    "tokens_token_hash_key": (
        f"INSERT INTO tokens (user_id, label, token_hash) VALUES ('{BOB}', 'cli', 't1')"
    ),
    "tokens_user_label_active_key": (
        f"INSERT INTO tokens (user_id, label, token_hash) VALUES ('{ALICE}', 'cli', 't2')"
    ),
    "carts_user_active_key": f"INSERT INTO carts (user_id) VALUES ('{ALICE}')",
    "cart_items_cart_dish_key": (
        f"INSERT INTO cart_items (cart_id, dish_id, quantity) VALUES ('{CART}', '{DISH}', 2)"
    ),
    "orders_confirmation_id_key": (
        "INSERT INTO orders (user_id, restaurant_id, status, total_paise, confirmation_id, "
        f"delivery_address_enc, eta_minutes) VALUES ('{ALICE}', '{SPOT}', 'PLACED', 100, "
        f"'{SOLO}', 'x', 20)"
    ),
    "group_carts_share_token_hash_key": (
        "INSERT INTO group_carts (host_user_id, restaurant_id, share_token_hash) "
        f"VALUES ('{BOB}', '{SPOT}', 's1')"
    ),
    "group_participants_group_user_key": (
        "INSERT INTO group_participants (group_cart_id, user_id, diet) "
        f"VALUES ('{GROUP}', '{ALICE}', 'veg')"
    ),
    "group_participants_host_key": (
        "INSERT INTO group_participants (group_cart_id, user_id, diet, is_host) "
        f"VALUES ('{GROUP}', '{BOB}', 'veg', true)"
    ),
    "group_cart_items_participant_dish_key": (
        "INSERT INTO group_cart_items (group_cart_id, participant_id, dish_id, quantity) "
        f"VALUES ('{GROUP}', '{HOST}', '{DISH}', 2)"
    ),
}


async def insert_valid(conn: AsyncConnection) -> None:
    for statement in VALID.split(";\n"):
        if statement.strip():
            await conn.exec_driver_sql(statement)


async def names(conn: AsyncConnection, sql: str) -> set[str]:
    return set((await conn.execute(text(sql))).scalars())


def test_migrations_undo_and_reapply(migrate: Migrate) -> None:
    async def leftovers(conn: AsyncConnection) -> set[str]:
        return await names(
            conn,
            "SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace "
            "AND relkind = 'r' UNION SELECT proname FROM pg_proc "
            "WHERE pronamespace = 'public'::regnamespace",
        )

    migrate("head")
    migrate("base")
    assert rolled_back(leftovers) == {"alembic_version"}
    migrate("head")


@pytest.mark.usefixtures("migrated")
class TestSchema:
    def test_every_table_exists(self) -> None:
        async def work(conn: AsyncConnection) -> set[str]:
            return await names(conn, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")

        assert rolled_back(work) == TABLES | {"alembic_version"}
        assert set(Base.metadata.tables) == TABLES

    @pytest.mark.filterwarnings("ignore:Did not recognize type 'vector'")
    def test_models_match_the_migrations(self) -> None:
        def diff(conn: Connection) -> list[object]:
            return list(compare_metadata(MigrationContext.configure(conn), Base.metadata))

        async def work(conn: AsyncConnection) -> list[object]:
            return await conn.run_sync(diff)

        assert rolled_back(work) == []

    def test_every_rule_has_a_bad_row(self) -> None:
        async def work(conn: AsyncConnection) -> tuple[set[str], set[str]]:
            checks = await names(
                conn,
                "SELECT conname FROM pg_constraint WHERE contype = 'c' "
                "AND connamespace = 'public'::regnamespace",
            )
            uniques = await names(
                conn,
                "SELECT indexrelid::regclass::text FROM pg_index "
                "JOIN pg_class ON pg_class.oid = indexrelid "
                "WHERE indisunique AND NOT indisprimary "
                "AND relnamespace = 'public'::regnamespace",
            )
            return checks, uniques

        checks, uniques = rolled_back(work)
        assert checks | uniques == set(BAD_ROWS)
        assert checks == {
            c.name
            for table in Base.metadata.tables.values()
            for c in table.constraints
            if isinstance(c, CheckConstraint)
        }

    @pytest.mark.parametrize("rule", BAD_ROWS)
    def test_bad_row_is_rejected(self, rule: str) -> None:
        async def work(conn: AsyncConnection) -> None:
            await insert_valid(conn)
            with pytest.raises(IntegrityError, match=f'"{rule}"'):
                await conn.exec_driver_sql(BAD_ROWS[rule])

        rolled_back(work)

    def test_partial_uniques_ignore_inactive_rows(self) -> None:
        async def work(conn: AsyncConnection) -> None:
            await insert_valid(conn)
            await conn.exec_driver_sql("UPDATE users SET deleted_at = now()")
            await conn.exec_driver_sql("UPDATE tokens SET revoked_at = now()")
            await conn.exec_driver_sql("UPDATE carts SET status = 'ordered'")
            for rule in (
                "users_email_active_key",
                "tokens_user_label_active_key",
                "carts_user_active_key",
            ):
                await conn.exec_driver_sql(BAD_ROWS[rule])

        rolled_back(work)

    def test_updated_at_moves_on_update(self) -> None:
        async def work(conn: AsyncConnection) -> bool:
            await conn.exec_driver_sql(
                "INSERT INTO users (email, password_hash, updated_at) "
                "VALUES ('a@x.in', 'h', '2020-01-01')"
            )
            await conn.exec_driver_sql("UPDATE users SET password_hash = 'h2'")
            return bool(await conn.scalar(text("SELECT updated_at = now() FROM users")))

        assert rolled_back(work)
