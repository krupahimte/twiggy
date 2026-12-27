"""A signed-in browser."""

from datetime import timedelta
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from twiggy_schemas.common import Timestamp

# Both the session and its cookies last this long after the latest request.
SESSION_TTL = timedelta(days=7)


class Session(BaseModel):
    model_config = ConfigDict(frozen=True)

    user_id: UUID
    # Not used yet. It allows a maximum age later without signing everyone out.
    created_at: Timestamp
