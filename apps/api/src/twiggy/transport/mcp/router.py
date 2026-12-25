"""The MCP endpoint, where AI assistants connect with an access token.

Stateless: every message stands alone and proves who sent it. Revoking a token therefore works at
once, and any server can answer any message.
"""

from importlib.metadata import version

from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from starlette.requests import Request
from starlette.types import Receive, Scope, Send

from twiggy.services.rate_limit_service import MCP_PER_TOKEN
from twiggy.transport.auth import token_user

PATH = "/mcp"


def build_server() -> Server:
    return Server("twiggy", title="Twiggy", version=version("twiggy"))


class McpEndpoint:
    def __init__(self, server: Server, origins: tuple[str, ...]) -> None:
        self.sessions = StreamableHTTPSessionManager(
            server,
            stateless=True,
            json_response=True,
            # Only browsers send an Origin. The Host is not checked, because a page that tricks a
            # browser into calling this address still has no token.
            security_settings=TransportSecuritySettings(
                allowed_origins=list(origins), validate_host=False
            ),
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        request = Request(scope, receive)
        request.state.user = await token_user(request, MCP_PER_TOKEN)
        await self.sessions.handle_request(scope, receive, send)
