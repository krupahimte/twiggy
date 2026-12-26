"""The cookie of a guest, who takes part in one group without an account.

It names the group and the participant, and nothing personal. Each group has its own cookie, and
it opens nothing else. The signature only proves that this API issued it: whether the guest is
still in the group is looked up on every request.
"""

import base64
import hmac
import json
from datetime import UTC, datetime
from hashlib import sha256
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request
from pydantic import BaseModel, ConfigDict, SecretStr, ValidationError
from starlette.responses import Response

from twiggy.domain.errors import SessionExpiredError, TokenMissingError
from twiggy.domain.group import LONGEST_GUEST, Caller
from twiggy.transport.auth import Auth, authenticated_user
from twiggy.transport.cookies import SESSION_COOKIE
from twiggy.transport.csrf import has_bearer

PREFIX = "twg_guest_"


class GuestPass(BaseModel):
    model_config = ConfigDict(extra="forbid")

    group_id: UUID
    participant_id: UUID
    exp: int


class GuestCookies:
    def __init__(self, secret: SecretStr, secure: bool) -> None:
        self.secret = secret
        self.secure = secure

    def give(
        self, response: Response, group_id: UUID, participant_id: UUID, until: datetime
    ) -> None:
        now = datetime.now(UTC)
        until = min(until, now + LONGEST_GUEST)
        guest = GuestPass(
            group_id=group_id, participant_id=participant_id, exp=int(until.timestamp())
        )
        body = base64.urlsafe_b64encode(guest.model_dump_json().encode()).decode().rstrip("=")
        response.set_cookie(
            f"{PREFIX}{group_id}",
            f"{body}.{self._sign(body)}",
            max_age=max(0, int((until - now).total_seconds())),
            path="/",
            secure=self.secure,
            httponly=True,
            samesite="lax",
        )

    def read(self, request: Request, group_id: UUID) -> UUID | None:
        """Return which participant this browser is in this group, or None."""
        body, _, signature = request.cookies.get(f"{PREFIX}{group_id}", "").partition(".")
        if not hmac.compare_digest(signature.encode(), self._sign(body).encode()):
            return None
        try:
            raw = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
            guest = GuestPass.model_validate(json.loads(raw))
        except (ValueError, ValidationError):
            return None
        # The name of a cookie is not signed, so the group inside is what counts.
        if guest.group_id != group_id or guest.exp <= datetime.now(UTC).timestamp():
            return None
        return guest.participant_id

    def _sign(self, body: str) -> str:
        # The prefix keeps this apart from anything else signed with the same secret.
        message = f"guest:{body}".encode()
        return hmac.new(self.secret.get_secret_value().encode(), message, sha256).hexdigest()


async def group_caller(group_id: UUID, request: Request, auth: Auth) -> Caller:
    """Who is asking about this group: a user, a guest of the group, or both."""
    guests: GuestCookies = request.app.state.guest_cookies
    guest = None if has_bearer(request) else guests.read(request, group_id)
    if not has_bearer(request) and SESSION_COOKIE not in request.cookies:
        if guest is None:
            raise TokenMissingError
        return Caller(participant_id=guest)
    try:
        user = await authenticated_user(request, auth)
    except SessionExpiredError:
        # A guest pass is still good after the account was signed out.
        if guest is None:
            raise
        return Caller(participant_id=guest)
    return Caller(user_id=user.id, participant_id=guest)


GroupCaller = Annotated[Caller, Depends(group_caller)]
