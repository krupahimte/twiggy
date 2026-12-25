"""A signed-in browser."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict

from twiggy_schemas.common import Timestamp


class Session(BaseModel):
    model_config = ConfigDict(frozen=True)

    user_id: UUID
    # Not used yet. It allows a maximum age later without signing everyone out.
    created_at: Timestamp
