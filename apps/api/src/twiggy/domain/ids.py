"""New IDs."""

import secrets
import time
from uuid import UUID


def uuid7() -> UUID:
    """Time-ordered UUID, so new primary keys land at the end of the index."""
    ms = time.time_ns() // 1_000_000
    value = ms << 80 | 0x7 << 76 | secrets.randbits(12) << 64 | 0b10 << 62 | secrets.randbits(62)
    return UUID(int=value)
