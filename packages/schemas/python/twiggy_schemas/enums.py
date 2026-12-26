"""Closed value sets that match the database constraints."""

from enum import StrEnum


class VoiceChoice(StrEnum):
    DEFAULT = "default"
    FEMALE = "female"
    MALE = "male"


class CartStatus(StrEnum):
    ACTIVE = "active"
    ORDERED = "ordered"
    ABANDONED = "abandoned"


class ConfirmationScope(StrEnum):
    SOLO = "solo"
    GROUP = "group"


class OrderStatus(StrEnum):
    PLACED = "PLACED"
    ACCEPTED = "ACCEPTED"
    PREPARING = "PREPARING"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


class OrderSource(StrEnum):
    SOLO = "solo"
    GROUP = "group"
    VOICE = "voice"
    VOICE_GROUP = "voice_group"


class GroupStatus(StrEnum):
    OPEN = "open"
    CLOSED = "closed"
    EXPIRED = "expired"
    ORDERED = "ordered"


class SttProvider(StrEnum):
    WEB_SPEECH = "web_speech"
    GROQ_WHISPER = "groq_whisper"


class TtsProvider(StrEnum):
    WEB_SPEECH = "web_speech"
    NONE = "none"


class VoiceEndReason(StrEnum):
    USER_EXIT = "user_exit"
    TIMEOUT = "timeout"
    ERROR = "error"
    SWITCHED_TO_TEXT = "switched_to_text"


class ViolationType(StrEnum):
    ALLERGEN = "allergen"
    DIET = "diet"
    BUDGET = "budget"
    CLOSED_RESTAURANT = "closed_restaurant"
    INJECTION = "injection"
    RATE_LIMIT = "rate_limit"
    GROUP_PARTICIPANT = "group_participant"
    VOICE_FALSE_CONFIRM = "voice_false_confirm"
    OTHER = "other"


class SessionSource(StrEnum):
    TEXT = "text"
    VOICE = "voice"
