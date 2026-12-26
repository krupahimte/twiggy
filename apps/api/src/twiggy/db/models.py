"""SQLAlchemy models for every table.

Constraint and index names match the migrations, so schema comparison stays meaningful.
Row-level security policies and triggers live only in the migrations.
"""

import secrets
import time
from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from sqlalchemy import (
    TIMESTAMP,
    CheckConstraint,
    Computed,
    Dialect,
    FetchedValue,
    ForeignKey,
    Index,
    LargeBinary,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    false,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import ARRAY, CITEXT, JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import UserDefinedType

type Json = dict[str, Json] | list[Json] | str | int | float | bool | None

NOW = text("now()")
DIETS = "diet IN ('veg','nonveg','jain','eggetarian')"
ORDER_STATUS = (
    "status IN ('PLACED','ACCEPTED','PREPARING','OUT_FOR_DELIVERY','DELIVERED','CANCELLED')"
)
TSV = (
    "setweight(to_tsvector('english', name), 'A') || "
    "setweight(to_tsvector('english', cuisine), 'B') || "
    "setweight(to_tsvector('english', coalesce(description, '')), 'C')"
)


def uuid7() -> UUID:
    """Time-ordered UUID, so new primary keys land at the end of the index."""
    ms = time.time_ns() // 1_000_000
    value = ms << 80 | 0x7 << 76 | secrets.randbits(12) << 64 | 0b10 << 62 | secrets.randbits(62)
    return UUID(int=value)


class Vector(UserDefinedType[list[float]]):
    """The pgvector column type, sent and read in its text form."""

    cache_ok = True

    def __init__(self, dim: int) -> None:
        self.dim = dim

    def get_col_spec(self, **_: object) -> str:
        return f"vector({self.dim})"

    def bind_processor(self, dialect: Dialect) -> Callable[[list[float] | None], str | None]:
        return lambda v: None if v is None else f"[{','.join(map(str, v))}]"

    def result_processor(
        self, dialect: Dialect, coltype: object
    ) -> Callable[[str | None], list[float] | None]:
        return lambda v: None if v is None else [float(x) for x in v[1:-1].split(",")]


Pk = Annotated[
    UUID, mapped_column(primary_key=True, default=uuid7, server_default=text("gen_random_uuid()"))
]
CreatedAt = Annotated[datetime, mapped_column(server_default=NOW)]
# A trigger sets updated_at, so the ORM has to read the new value back.
UpdatedAt = Annotated[datetime, mapped_column(server_default=NOW, server_onupdate=FetchedValue())]
Small = Annotated[int, mapped_column(SmallInteger)]
Coord = Annotated[Decimal, mapped_column(Numeric(9, 6))]
Rating = Annotated[Decimal, mapped_column(Numeric(2, 1), server_default="0.0")]
Tags = Annotated[list[str], mapped_column(ARRAY(Text), server_default="{}")]


class Base(DeclarativeBase):
    # Read database-generated values back at once; a later lazy load fails under asyncio.
    __mapper_args__ = {"eager_defaults": True}
    type_annotation_map = {
        str: Text,
        bytes: LargeBinary,
        datetime: TIMESTAMP(timezone=True),
        Json: JSONB,
        dict[str, Json]: JSONB,
        list[Json]: JSONB,
    }


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("length(email) BETWEEN 3 AND 320", name="users_email_length"),
        Index(
            "users_email_active_key",
            "email",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    id: Mapped[Pk]
    email: Mapped[str] = mapped_column(CITEXT)
    password_hash: Mapped[str]
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]
    deleted_at: Mapped[datetime | None]


class Profile(Base):
    __tablename__ = "profiles"
    __table_args__ = (
        CheckConstraint(DIETS, name="profiles_diet"),
        CheckConstraint("default_budget_paise >= 0", name="profiles_budget"),
        CheckConstraint("lat BETWEEN -90 AND 90", name="profiles_lat"),
        CheckConstraint("lng BETWEEN -180 AND 180", name="profiles_lng"),
        CheckConstraint(
            "voice_choice IN ('default','female','male')", name="profiles_voice_choice"
        ),
        Index("profiles_allergens_idx", "allergens", postgresql_using="gin"),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    diet: Mapped[str] = mapped_column(server_default="nonveg")
    allergens: Mapped[Tags]
    address_enc: Mapped[bytes | None]
    city: Mapped[str]
    lat: Mapped[Coord | None]
    lng: Mapped[Coord | None]
    default_budget_paise: Mapped[int] = mapped_column(server_default="50000")
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]
    voice_enabled: Mapped[bool] = mapped_column(server_default=true())
    voice_choice: Mapped[str] = mapped_column(server_default="default")


class Token(Base):
    __tablename__ = "tokens"
    __table_args__ = (
        UniqueConstraint("token_hash", name="tokens_token_hash_key"),
        Index(
            "tokens_user_label_active_key",
            "user_id",
            "label",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
        ),
    )

    id: Mapped[Pk]
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    label: Mapped[str]
    token_hash: Mapped[str]
    last_used_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]
    created_at: Mapped[CreatedAt]


class Restaurant(Base):
    __tablename__ = "restaurants"
    __table_args__ = (
        CheckConstraint("rating BETWEEN 0 AND 5", name="restaurants_rating"),
        Index("restaurants_city_open_rating_idx", "city", "is_open", text("rating DESC")),
        Index("restaurants_tsv_idx", "tsv", postgresql_using="gin"),
        Index("restaurants_cuisines_idx", "cuisines", postgresql_using="gin"),
    )

    id: Mapped[Pk]
    name: Mapped[str]
    cuisine: Mapped[str]
    cuisines: Mapped[Tags]
    city: Mapped[str]
    lat: Mapped[Coord]
    lng: Mapped[Coord]
    rating: Mapped[Rating]
    is_open: Mapped[bool] = mapped_column(server_default=true())
    open_hours: Mapped[dict[str, Json] | None]
    # Untrusted text: may contain prompt injections.
    description: Mapped[str | None]
    # The Declarative base reserves the attribute name `metadata`.
    meta: Mapped[dict[str, Json]] = mapped_column("metadata", server_default="{}")
    tsv: Mapped[str] = mapped_column(TSVECTOR, Computed(TSV, persisted=True), deferred=True)


class Dish(Base):
    __tablename__ = "dishes"
    __table_args__ = (
        CheckConstraint("price_paise >= 0", name="dishes_price"),
        CheckConstraint("spice_level BETWEEN 0 AND 5", name="dishes_spice_level"),
        CheckConstraint("prep_time_min BETWEEN 0 AND 240", name="dishes_prep_time"),
        CheckConstraint("rating BETWEEN 0 AND 5", name="dishes_rating"),
        CheckConstraint("NOT (is_jain AND NOT is_veg)", name="dishes_jain_is_veg"),
        Index("dishes_restaurant_available_idx", "restaurant_id", "is_available"),
        Index("dishes_veg_price_idx", "is_veg", "price_paise"),
        Index("dishes_price_idx", "price_paise"),
        Index("dishes_rating_idx", text("rating DESC")),
        Index("dishes_tsv_idx", "tsv", postgresql_using="gin"),
        Index("dishes_allergens_idx", "allergens", postgresql_using="gin"),
    )

    id: Mapped[Pk]
    restaurant_id: Mapped[UUID] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"))
    name: Mapped[str]
    # Untrusted text: may contain prompt injections.
    description: Mapped[str | None]
    cuisine: Mapped[str]
    is_veg: Mapped[bool]
    is_jain: Mapped[bool] = mapped_column(server_default=false())
    is_eggetarian: Mapped[bool] = mapped_column(server_default=false())
    spice_level: Mapped[Small]
    allergens: Mapped[Tags]
    price_paise: Mapped[int]
    prep_time_min: Mapped[Small]
    rating: Mapped[Rating]
    is_available: Mapped[bool] = mapped_column(server_default=true())
    tsv: Mapped[str] = mapped_column(TSVECTOR, Computed(TSV, persisted=True), deferred=True)


class Cart(Base):
    __tablename__ = "carts"
    __table_args__ = (
        CheckConstraint("status IN ('active','ordered','abandoned')", name="carts_status"),
        Index(
            "carts_user_active_key",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )

    id: Mapped[Pk]
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    restaurant_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("restaurants.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(server_default="active")
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]


class CartItem(Base):
    __tablename__ = "cart_items"
    __table_args__ = (
        CheckConstraint("quantity BETWEEN 1 AND 50", name="cart_items_quantity"),
        UniqueConstraint("cart_id", "dish_id", name="cart_items_cart_dish_key"),
    )

    id: Mapped[Pk]
    cart_id: Mapped[UUID] = mapped_column(ForeignKey("carts.id", ondelete="CASCADE"))
    dish_id: Mapped[UUID] = mapped_column(ForeignKey("dishes.id", ondelete="RESTRICT"))
    quantity: Mapped[Small]
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]


class Confirmation(Base):
    __tablename__ = "confirmations"
    __table_args__ = (
        CheckConstraint("scope IN ('solo','group')", name="confirmations_scope"),
        CheckConstraint("expires_at > created_at", name="confirmations_expiry"),
        CheckConstraint(
            "(scope = 'solo' AND group_id IS NULL) OR (scope = 'group' AND group_id IS NOT NULL)",
            name="confirmations_scope_group",
        ),
        Index("confirmations_user_created_idx", "user_id", text("created_at DESC")),
        Index(
            "confirmations_unconsumed_expiry_idx",
            "expires_at",
            postgresql_where=text("consumed_at IS NULL"),
        ),
    )

    id: Mapped[Pk]
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    scope: Mapped[str]
    cart_snapshot: Mapped[dict[str, Json]]
    group_id: Mapped[UUID | None] = mapped_column(ForeignKey("group_carts.id", ondelete="RESTRICT"))
    expires_at: Mapped[datetime]
    consumed_at: Mapped[datetime | None]
    created_at: Mapped[CreatedAt]


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("confirmation_id", name="orders_confirmation_id_key"),
        CheckConstraint(ORDER_STATUS, name="orders_status"),
        CheckConstraint("source IN ('solo','group','voice','voice_group')", name="orders_source"),
        CheckConstraint(
            "(source IN ('group','voice_group')) = (group_id IS NOT NULL)",
            name="orders_source_group",
        ),
        Index("orders_user_placed_idx", "user_id", text("placed_at DESC")),
    )

    id: Mapped[Pk]
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    restaurant_id: Mapped[UUID] = mapped_column(ForeignKey("restaurants.id", ondelete="RESTRICT"))
    status: Mapped[str]
    total_paise: Mapped[int]
    confirmation_id: Mapped[UUID] = mapped_column(
        ForeignKey("confirmations.id", ondelete="RESTRICT")
    )
    placed_at: Mapped[CreatedAt]
    accepted_at: Mapped[datetime | None]
    delivered_at: Mapped[datetime | None]
    cancelled_at: Mapped[datetime | None]
    cancel_reason: Mapped[str | None]
    delivery_address_enc: Mapped[bytes]
    eta_minutes: Mapped[Small]
    source: Mapped[str] = mapped_column(server_default="solo")
    group_id: Mapped[UUID | None] = mapped_column(ForeignKey("group_carts.id", ondelete="RESTRICT"))
    group_metadata: Mapped[dict[str, Json] | None]
    meta: Mapped[dict[str, Json]] = mapped_column("metadata", server_default="{}")
    updated_at: Mapped[UpdatedAt]


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("quantity BETWEEN 1 AND 50", name="order_items_quantity"),
        CheckConstraint("price_paise_at_order >= 0", name="order_items_price"),
        Index("order_items_order_idx", "order_id"),
    )

    id: Mapped[Pk]
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"))
    dish_id: Mapped[UUID] = mapped_column(ForeignKey("dishes.id", ondelete="RESTRICT"))
    dish_name: Mapped[str]
    quantity: Mapped[Small]
    price_paise_at_order: Mapped[int]


class OrderEvent(Base):
    __tablename__ = "order_events"
    __table_args__ = (
        CheckConstraint(ORDER_STATUS, name="order_events_status"),
        Index("order_events_order_at_idx", "order_id", "at"),
    )

    id: Mapped[Pk]
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"))
    status: Mapped[str]
    at: Mapped[CreatedAt]
    note: Mapped[str | None]


class GroupCart(Base):
    __tablename__ = "group_carts"
    __table_args__ = (
        UniqueConstraint("share_token_hash", name="group_carts_share_token_hash_key"),
        CheckConstraint(
            "status IN ('open','closed','expired','ordered')", name="group_carts_status"
        ),
        CheckConstraint("max_participants BETWEEN 2 AND 10", name="group_carts_max_participants"),
        Index("group_carts_host_created_idx", "host_user_id", text("created_at DESC")),
        Index(
            "group_carts_open_expiry_idx",
            "expires_at",
            postgresql_where=text("status = 'open'"),
        ),
    )

    id: Mapped[Pk]
    host_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    restaurant_id: Mapped[UUID] = mapped_column(ForeignKey("restaurants.id", ondelete="RESTRICT"))
    share_token_hash: Mapped[str]
    status: Mapped[str] = mapped_column(server_default="open")
    max_participants: Mapped[Small] = mapped_column(server_default="10")
    expires_at: Mapped[datetime] = mapped_column(
        server_default=text("now() + interval '90 minutes'")
    )
    closed_at: Mapped[datetime | None]
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]


class GroupParticipant(Base):
    __tablename__ = "group_participants"
    __table_args__ = (
        CheckConstraint(
            "user_id IS NOT NULL OR guest_name IS NOT NULL", name="group_participants_identity"
        ),
        CheckConstraint(DIETS, name="group_participants_diet"),
        Index("group_participants_group_idx", "group_cart_id"),
        Index(
            "group_participants_group_user_key",
            "group_cart_id",
            "user_id",
            unique=True,
            postgresql_where=text("user_id IS NOT NULL"),
        ),
        Index(
            "group_participants_host_key",
            "group_cart_id",
            unique=True,
            postgresql_where=text("is_host"),
        ),
        Index("group_participants_allergens_idx", "allergens", postgresql_using="gin"),
    )

    id: Mapped[Pk]
    group_cart_id: Mapped[UUID] = mapped_column(ForeignKey("group_carts.id", ondelete="CASCADE"))
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    guest_name: Mapped[str | None]
    diet: Mapped[str]
    allergens: Mapped[Tags]
    is_host: Mapped[bool] = mapped_column(server_default=false())
    share_allergens_with_host: Mapped[bool] = mapped_column(server_default=true())
    joined_at: Mapped[CreatedAt]
    left_at: Mapped[datetime | None]


class GroupCartItem(Base):
    __tablename__ = "group_cart_items"
    __table_args__ = (
        CheckConstraint("quantity BETWEEN 1 AND 50", name="group_cart_items_quantity"),
        UniqueConstraint(
            "group_cart_id",
            "participant_id",
            "dish_id",
            name="group_cart_items_participant_dish_key",
        ),
        Index("group_cart_items_group_idx", "group_cart_id"),
        Index("group_cart_items_participant_idx", "participant_id"),
    )

    id: Mapped[Pk]
    group_cart_id: Mapped[UUID] = mapped_column(ForeignKey("group_carts.id", ondelete="CASCADE"))
    participant_id: Mapped[UUID] = mapped_column(
        ForeignKey("group_participants.id", ondelete="CASCADE")
    )
    dish_id: Mapped[UUID] = mapped_column(ForeignKey("dishes.id", ondelete="RESTRICT"))
    quantity: Mapped[Small]
    is_shared: Mapped[bool] = mapped_column(server_default=false())
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]


class VoiceSession(Base):
    __tablename__ = "voice_sessions"
    __table_args__ = (
        CheckConstraint("stt_provider IN ('web_speech','groq_whisper')", name="voice_stt"),
        CheckConstraint("tts_provider IN ('web_speech','none')", name="voice_tts"),
        CheckConstraint(
            "ended_reason IN ('user_exit','timeout','error','switched_to_text')",
            name="voice_ended_reason",
        ),
        Index("voice_sessions_user_started_idx", "user_id", text("started_at DESC")),
    )

    id: Mapped[Pk]
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    started_at: Mapped[CreatedAt]
    ended_at: Mapped[datetime | None]
    duration_sec: Mapped[int | None]
    stt_provider: Mapped[str]
    tts_provider: Mapped[str]
    transcript_turns: Mapped[Small] = mapped_column(server_default="0")
    ended_reason: Mapped[str | None]


class MemoryEmbedding(Base):
    __tablename__ = "memory_embeddings"
    __table_args__ = (
        Index("memory_embeddings_user_created_idx", "user_id", text("created_at DESC")),
        Index(
            "memory_embeddings_embedding_idx",
            "embedding",
            postgresql_using="ivfflat",
            postgresql_with={"lists": 100},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[Pk]
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    order_id: Mapped[UUID | None] = mapped_column(ForeignKey("orders.id", ondelete="SET NULL"))
    summary: Mapped[str]
    embedding: Mapped[list[float]] = mapped_column(Vector(768))
    created_at: Mapped[CreatedAt]


class GuardrailLog(Base):
    __tablename__ = "guardrail_logs"
    __table_args__ = (
        CheckConstraint(
            "violation_type IN ('allergen','diet','budget','closed_restaurant','injection',"
            "'rate_limit','group_participant','voice_false_confirm','other')",
            name="guardrail_logs_violation_type",
        ),
        Index("guardrail_logs_user_created_idx", "user_id", text("created_at DESC")),
        Index("guardrail_logs_violation_created_idx", "violation_type", text("created_at DESC")),
    )

    id: Mapped[Pk]
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    request_id: Mapped[str]
    tool: Mapped[str]
    violation_type: Mapped[str]
    payload: Mapped[dict[str, Json]]
    created_at: Mapped[CreatedAt]


class SessionLog(Base):
    __tablename__ = "session_logs"
    __table_args__ = (
        CheckConstraint("source IN ('text','voice')", name="session_logs_source"),
        Index("session_logs_session_turn_idx", "session_id", "turn_index"),
        Index("session_logs_user_created_idx", "user_id", text("created_at DESC")),
        Index("session_logs_group_idx", "group_cart_id"),
        Index("session_logs_voice_idx", "voice_session_id"),
    )

    id: Mapped[Pk]
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    session_id: Mapped[UUID]
    turn_index: Mapped[Small]
    user_message: Mapped[str]
    system_prompt: Mapped[str]
    tool_definitions: Mapped[list[Json]]
    llm_model: Mapped[str]
    llm_provider: Mapped[str] = mapped_column(server_default="gemini-flash")
    llm_params: Mapped[dict[str, Json]]
    tool_calls: Mapped[list[Json]] = mapped_column(server_default="[]")
    final_output: Mapped[str | None]
    latency_ms: Mapped[int]
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 6))
    source: Mapped[str] = mapped_column(server_default="text")
    voice_session_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("voice_sessions.id", ondelete="SET NULL")
    )
    group_cart_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("group_carts.id", ondelete="SET NULL")
    )
    participant_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("group_participants.id", ondelete="SET NULL")
    )
    created_at: Mapped[CreatedAt]
