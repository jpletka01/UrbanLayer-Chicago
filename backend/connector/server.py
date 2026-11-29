"""The MCP resource server at ``/mcp`` (Streamable HTTP), on the ``mcp`` Python SDK (PRD §7, §10).

Imported only when ``MCP_ENABLED`` is on (``backend/connector/__init__.py``): a new dependency must not be able
to crash the site at boot (Item 138).

- Our own ``TokenVerifier``: the opaque token's hash looked up in SQLite (active, unexpired), then the account's
  place on the allowlist. ``validate_token_resource=True`` makes the SDK refuse a token issued for another
  resource. A plan that lapsed is NOT a 401: the tool answers ``isError`` (a 401 sends the client back through
  sign-in, PRD §4).
- Stateless, JSON responses: nothing per session lives in this process, so a deploy can't strand a client.
- The ASGI wrapper drops the ``Cookie`` header before the SDK sees the request (``/mcp`` never reads cookies,
  so a browser session can't become a tool call) and rewrites the 401's ``WWW-Authenticate`` to the PRD's
  exact value (the SDK's omits ``scope``).
"""

from __future__ import annotations

import contextlib
import logging
import time
from typing import Annotated

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp_types import CallToolResult, TextContent, ToolAnnotations

from backend.config import get_settings
from backend.connector import config, find_parcel as fp, store
from backend.connector.envelope import MAX_CHARS, Envelope
from backend.connector.oauth import effective_user, is_allowed, is_pro

log = logging.getLogger(__name__)

INSTRUCTIONS = (
    "UrbanLayer looks up Chicago parcels from public records. Call find_parcel first for any address or PIN. "
    "Each result labels every fact as a record, a code rule, a calculation or an unknown; repeat each "
    "warnings[].must_say line to the user, cite the sources given, and never state a number that isn't in a "
    "result. Results are a screening analysis, not a zoning determination."
)

FIND_PARCEL_DESCRIPTION = (
    "Find the Chicago parcel (Cook County PIN) an address or PIN names. Call this first for any address. "
    "Returns identity.status: verified (one parcel), multiple (the address covers several lots; every candidate "
    "PIN is listed, and figures for one PIN describe that lot only), approximate (no parcel record matched; only "
    "a street point) or not_found. It does not check zoning, lot area, taxes or overlays."
)


class Verifier:
    """``TokenVerifier`` over our SQLite token store."""

    async def verify_token(self, token: str) -> AccessToken | None:
        row = await store.access_token_row(token)
        if row is None:
            return None
        user = await effective_user(row["user_id"])
        if not is_allowed(user):
            return None
        return AccessToken(
            token=token,
            client_id=row["client_id"],
            scopes=row["scope"].split(),
            expires_at=row["expires_at"],
            resource=row["resource"],
            subject=row["user_id"],
            claims={"iss": config.issuer(), "family": row["family"]},
        )


def _www_authenticate(has_credentials: bool) -> bytes:
    parts = ['error="invalid_token"'] if has_credentials else []
    parts += [f'resource_metadata="{config.resource_metadata_url()}"', f'scope="{config.SCOPE}"']
    return ("Bearer " + ", ".join(parts)).encode()


_seen_clients: set[tuple[str, str]] = set()


def _note_client(headers: list[tuple[bytes, bytes]]) -> None:
    """Phase 0 records each client's protocol version: one log line per distinct (version, user agent)."""
    h = {k.lower(): v.decode("latin-1")[:200] for k, v in headers}
    key = (h.get(b"mcp-protocol-version", "none"), h.get(b"user-agent", "none"))
    if key not in _seen_clients and len(_seen_clients) < 200:
        _seen_clients.add(key)
        log.info("mcp client seen protocol=%s user_agent=%r", *key)


class McpAsgi:
    """``/mcp`` as an ASGI app inside the FastAPI app: no cookies in, the PRD's WWW-Authenticate out."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = [(k, v) for k, v in scope.get("headers", []) if k.lower() != b"cookie"]
        has_credentials = any(k.lower() == b"authorization" for k, _ in headers)
        _note_client(headers)
        scope = {**scope, "headers": headers}

        async def _send(message):
            if message["type"] == "http.response.start" and message.get("status") == 401:
                kept = [(k, v) for k, v in message.get("headers", []) if k.lower() != b"www-authenticate"]
                message = {**message, "headers": kept + [(b"www-authenticate", _www_authenticate(has_credentials))]}
            await send(message)

        await self.app(scope, receive, _send)


def _lapsed_result() -> CallToolResult:
    text = (f"Your UrbanLayer Pro plan has ended, so UrbanLayer can't answer this. See plans: "
            f"{config.public_origin()}/pricing")
    return CallToolResult(content=[TextContent(type="text", text=text)], is_error=True)


async def _run_tool(tool: str, body) -> CallToolResult:
    """Pro check, the MCP Socrata token, telemetry (no arguments logged), and the size cap around one call."""
    from backend.retrieval.socrata import MCP_APP_TOKEN

    tok = get_access_token()
    user_id = tok.subject if tok else ""
    client_id = tok.client_id if tok else ""
    started = time.perf_counter()
    status, error_class = "error", None
    try:
        user = await effective_user(user_id) if user_id else None
        if not is_allowed(user):
            status = "refused"
            return CallToolResult(content=[TextContent(type="text", text="This account can't use the connector.")],
                                  is_error=True)
        if not is_pro(user):
            status = "lapsed"
            return _lapsed_result()
        if tok and tok.claims and tok.claims.get("family"):
            await store.touch_family(tok.claims["family"])
        token = get_settings().mcp_socrata_app_token or None
        reset = MCP_APP_TOKEN.set(token)
        try:
            env: Envelope = await body()
        finally:
            MCP_APP_TOKEN.reset(reset)
        data = env.dump()
        text = fp.summary_text(env)
        status = env.status
        if len(text) + len(str(data)) > MAX_CHARS:
            log.warning("mcp %s result over %d characters", tool, MAX_CHARS)
        return CallToolResult(content=[TextContent(type="text", text=text)], structured_content=data)
    except fp.BadInput as exc:
        status, error_class = "bad_input", "BadInput"
        return CallToolResult(content=[TextContent(type="text", text=str(exc))], is_error=True)
    except Exception as exc:  # noqa: BLE001 — never a traceback to the client; the class is logged
        error_class = type(exc).__name__
        log.warning("mcp %s failed: %s", tool, error_class)
        return CallToolResult(content=[TextContent(type="text", text="UrbanLayer couldn't complete this lookup "
                                                                     "right now. Try again shortly.")],
                              is_error=True)
    finally:
        await store.log_call(user_id=user_id or "unknown", client_id=client_id or "unknown", tool=tool,
                             status=status, ms=int((time.perf_counter() - started) * 1000), units=1,
                             error_class=error_class)


def build_server() -> MCPServer:
    server = MCPServer(
        name="UrbanLayer Chicago",
        instructions=INSTRUCTIONS,
        website_url=config.public_origin(),
        token_verifier=Verifier(),
        auth=AuthSettings(
            issuer_url=config.issuer(),
            resource_server_url=config.resource_url(),
            required_scopes=[config.SCOPE],
            validate_token_resource=True,
        ),
    )

    @server.tool(
        name="find_parcel",
        title="Find a Chicago parcel",
        description=FIND_PARCEL_DESCRIPTION,
        annotations=ToolAnnotations(read_only_hint=True, open_world_hint=True),
    )
    async def find_parcel(address: str | None = None, pin: str | None = None) -> Annotated[CallToolResult, Envelope]:
        """Find the parcel an address or PIN names."""
        return await _run_tool("find_parcel", lambda: fp.find_parcel(address=address, pin=pin))

    if get_settings().mcp_size_probe:
        @server.tool(
            name="size_probe",
            title="Size probe (UrbanLayer Phase 0 test)",
            description=("A test tool for UrbanLayer's own setup, not for answering questions: returns `chars` "
                         "characters of filler text so the largest result this app accepts can be measured. "
                         "Only call it when the user asks for a size probe."),
            annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False),
        )
        async def size_probe(chars: int) -> str:
            n = max(1, min(int(chars), SIZE_PROBE_MAX))
            log.info("mcp size_probe chars=%d", n)
            head = f"SIZE PROBE {n} characters. "
            return (head + "abcdefghij" * (n // 10 + 1))[:n - 4] + " END"

    return server


SIZE_PROBE_MAX = 400_000


def build_app():
    """(ASGI app for the ``/mcp`` route, the session manager to run in the app's lifespan)."""
    server = build_server()
    starlette_app = server.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        # Host/Origin checks guard servers on localhost against DNS rebinding. This one is public and takes
        # bearer tokens only (no cookies reach it), so they'd only refuse clients we haven't recorded yet.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    return McpAsgi(starlette_app), server.session_manager


@contextlib.asynccontextmanager
async def running(session_manager):
    async with session_manager.run():
        yield
