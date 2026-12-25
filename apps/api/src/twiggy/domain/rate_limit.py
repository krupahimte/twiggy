"""Rate limits and how much of one is used."""

from dataclasses import dataclass
from datetime import timedelta


@dataclass(frozen=True)
class Limit:
    name: str
    requests: int
    window: timedelta


@dataclass(frozen=True)
class Usage:
    allowed: bool
    limit: int
    remaining: int
    # When the next slot frees up: Unix time, and seconds from now.
    reset_at: int
    retry_after: int
