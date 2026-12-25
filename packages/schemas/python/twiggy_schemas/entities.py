"""Stored entities, one per table. These stay on the server and may hold hashes and ciphertext."""

from decimal import Decimal
from uuid import UUID

from pydantic import Field, JsonValue

from twiggy_schemas.catalog import OpenHours
from twiggy_schemas.common import (
    Allergen,
    Diet,
    Model,
    Paise,
    Quantity,
    Rating,
    SpiceLevel,
    Timestamp,
)
from twiggy_schemas.enums import (
    CartStatus,
    ConfirmationScope,
    GroupStatus,
    OrderSource,
    OrderStatus,
    SessionSource,
    SttProvider,
    TtsProvider,
    ViolationType,
    VoiceChoice,
    VoiceEndReason,
)


class User(Model):
    id: UUID
    email: str
    password_hash: str = Field(repr=False)
    created_at: Timestamp
    updated_at: Timestamp
    deleted_at: Timestamp | None


class Profile(Model):
    user_id: UUID
    diet: Diet
    allergens: list[Allergen]
    address_enc: bytes | None = Field(repr=False)
    city: str
    lat: Decimal | None
    lng: Decimal | None
    default_budget_paise: Paise
    created_at: Timestamp
    updated_at: Timestamp
    voice_enabled: bool
    voice_choice: VoiceChoice


class Token(Model):
    id: UUID
    user_id: UUID
    label: str
    token_hash: str = Field(repr=False)
    last_used_at: Timestamp | None
    revoked_at: Timestamp | None
    created_at: Timestamp


class Restaurant(Model):
    id: UUID
    name: str
    cuisine: str
    cuisines: list[str]
    city: str
    lat: Decimal
    lng: Decimal
    rating: Rating
    is_open: bool
    open_hours: OpenHours | None
    description: str | None
    meta: dict[str, JsonValue]


class Dish(Model):
    id: UUID
    restaurant_id: UUID
    name: str
    description: str | None
    cuisine: str
    is_veg: bool
    is_jain: bool
    is_eggetarian: bool
    spice_level: SpiceLevel
    allergens: list[Allergen]
    price_paise: Paise
    prep_time_min: int
    rating: Rating
    is_available: bool


class Cart(Model):
    id: UUID
    user_id: UUID
    restaurant_id: UUID | None
    status: CartStatus
    created_at: Timestamp
    updated_at: Timestamp


class CartItem(Model):
    id: UUID
    cart_id: UUID
    dish_id: UUID
    quantity: Quantity
    created_at: Timestamp
    updated_at: Timestamp


class Confirmation(Model):
    id: UUID
    user_id: UUID
    scope: ConfirmationScope
    cart_snapshot: dict[str, JsonValue]
    group_id: UUID | None
    expires_at: Timestamp
    consumed_at: Timestamp | None
    created_at: Timestamp


class Order(Model):
    id: UUID
    user_id: UUID
    restaurant_id: UUID
    status: OrderStatus
    total_paise: Paise
    confirmation_id: UUID
    placed_at: Timestamp
    accepted_at: Timestamp | None
    delivered_at: Timestamp | None
    cancelled_at: Timestamp | None
    cancel_reason: str | None
    delivery_address_enc: bytes = Field(repr=False)
    eta_minutes: int
    source: OrderSource
    group_id: UUID | None
    group_metadata: dict[str, JsonValue] | None
    meta: dict[str, JsonValue]
    updated_at: Timestamp


class OrderItem(Model):
    id: UUID
    order_id: UUID
    dish_id: UUID
    dish_name: str
    quantity: Quantity
    price_paise_at_order: Paise


class OrderEvent(Model):
    id: UUID
    order_id: UUID
    status: OrderStatus
    at: Timestamp
    note: str | None


class GroupCart(Model):
    id: UUID
    host_user_id: UUID
    restaurant_id: UUID
    share_token_hash: str = Field(repr=False)
    status: GroupStatus
    max_participants: int
    expires_at: Timestamp
    closed_at: Timestamp | None
    created_at: Timestamp
    updated_at: Timestamp


class GroupParticipant(Model):
    id: UUID
    group_cart_id: UUID
    user_id: UUID | None
    guest_name: str | None
    diet: Diet
    allergens: list[Allergen]
    is_host: bool
    share_allergens_with_host: bool
    joined_at: Timestamp
    left_at: Timestamp | None


class GroupCartItem(Model):
    id: UUID
    group_cart_id: UUID
    participant_id: UUID
    dish_id: UUID
    quantity: Quantity
    is_shared: bool
    created_at: Timestamp
    updated_at: Timestamp


class VoiceSession(Model):
    id: UUID
    user_id: UUID
    started_at: Timestamp
    ended_at: Timestamp | None
    duration_sec: int | None
    stt_provider: SttProvider
    tts_provider: TtsProvider
    transcript_turns: int
    ended_reason: VoiceEndReason | None


class MemoryEmbedding(Model):
    id: UUID
    user_id: UUID
    order_id: UUID | None
    summary: str
    embedding: list[float] = Field(min_length=768, max_length=768, repr=False)
    created_at: Timestamp


class GuardrailLog(Model):
    id: UUID
    user_id: UUID | None
    request_id: str
    tool: str
    violation_type: ViolationType
    payload: dict[str, JsonValue]
    created_at: Timestamp


class SessionLog(Model):
    id: UUID
    user_id: UUID
    session_id: UUID
    turn_index: int
    user_message: str
    system_prompt: str
    tool_definitions: list[JsonValue]
    llm_model: str
    llm_provider: str
    llm_params: dict[str, JsonValue]
    tool_calls: list[JsonValue]
    final_output: str | None
    latency_ms: int
    cost_usd: Decimal
    source: SessionSource
    voice_session_id: UUID | None
    group_cart_id: UUID | None
    participant_id: UUID | None
    created_at: Timestamp
