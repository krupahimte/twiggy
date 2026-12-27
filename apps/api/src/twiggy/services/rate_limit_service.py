"""How often each caller may do something."""

from datetime import timedelta

from twiggy.domain.rate_limit import Limit, Usage
from twiggy.repositories.rate_limit_repo import RateLimitRepo

AUTH_PER_IP = Limit("auth-ip", requests=10, window=timedelta(minutes=1))
API_PER_TOKEN = Limit("api-token", requests=120, window=timedelta(minutes=1))
MCP_PER_TOKEN = Limit("mcp-token", requests=60, window=timedelta(minutes=1))
PREVIEW_PER_USER = Limit("preview-user", requests=20, window=timedelta(minutes=1))
# Each token has a limit of its own, so many of them would be a way around it. One chat message
# takes one.
TOKENS_PER_USER = Limit("tokens-user", requests=30, window=timedelta(minutes=1))
# Model calls. One message takes up to eight, usually two to four.
AGENT_PER_USER = Limit("agent-user", requests=30, window=timedelta(minutes=1))
# Speech to text costs us something for every second.
STT_PER_USER = Limit("stt-user", requests=20, window=timedelta(minutes=1))
VOICE_PER_USER = Limit("voice-user", requests=60, window=timedelta(minutes=1))
# Guessing a link is hopeless, but looking one up needs no account.
INVITE_PER_IP = Limit("invite-ip", requests=60, window=timedelta(minutes=1))
JOIN_PER_LINK = Limit("join-link", requests=300, window=timedelta(hours=1))
PLACE_PER_USER = Limit("place-user", requests=10, window=timedelta(minutes=1))


class RateLimitService:
    def __init__(self, repo: RateLimitRepo) -> None:
        self.repo = repo

    async def use(self, limit: Limit, subject: str) -> Usage:
        """Count a request. The caller must refuse it if `allowed` is false."""
        return await self.repo.hit(limit, subject)
