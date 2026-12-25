"""Data carried by server-sent events. The event name travels outside the data."""

from uuid import UUID

from twiggy_schemas.common import Model, Timestamp
from twiggy_schemas.enums import OrderStatus
from twiggy_schemas.group import GroupItemChangeResponse, GroupParticipantResponse, GroupTotals


class StatusChangedEvent(Model):
    status: OrderStatus
    at: Timestamp


class EtaUpdatedEvent(Model):
    """Inferred: every field."""

    eta_minutes: int
    at: Timestamp


class OrderCancelledEvent(Model):
    """Inferred: every field."""

    reason: str | None
    at: Timestamp


class OrderDeliveredEvent(Model):
    """Inferred: every field."""

    at: Timestamp


class ParticipantJoinedEvent(Model):
    """Everyone gets the same event, so allergens follow the sharing choice.

    Inferred: every field.
    """

    participant: GroupParticipantResponse


class ParticipantLeftEvent(Model):
    """Inferred: every field."""

    participant_id: UUID
    at: Timestamp


class ItemAddedEvent(GroupItemChangeResponse):
    """Inferred: every field."""


class ItemUpdatedEvent(GroupItemChangeResponse):
    """Inferred: every field."""


class ItemRemovedEvent(Model):
    """Inferred: every field."""

    item_id: UUID
    totals: GroupTotals


class CartClosedEvent(Model):
    """Inferred: every field."""

    at: Timestamp


class OrderPlacedEvent(Model):
    """Inferred: every field."""

    order_id: UUID
    at: Timestamp
