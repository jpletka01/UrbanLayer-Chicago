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
- Seven tools (PRD §5): ``find_parcel``, ``screen_parcels``, ``get_parcel_profile``, ``search_code``,
  ``get_code_section``, and Phase 2's ``get_deep_analysis`` and ``neighborhood_snapshot``. ``_run_tool`` wraps each: the account, the limits (``limits.py``, Item 149), the MCP
  Socrata token, the call log with units, and the 16k size check.
"""

from __future__ import annotations

import contextlib
import logging
import time
from typing import Annotated, Literal

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp_types import CallToolResult, TextContent, ToolAnnotations

from backend.config import get_settings
from backend.connector import code, config, deep, limits, neighborhood, profile, screen, store
from backend.connector import find_parcel as fp
from backend.connector.envelope import MAX_CHARS, Envelope
from backend.connector.oauth import effective_user, is_allowed, is_pro

log = logging.getLogger(__name__)

ProfileSection = Literal["zoning", "lot", "overlays", "taxes", "incentives", "area", "comps", "activity"]
DeepSection = Literal["build", "approval", "money", "market"]

INSTRUCTIONS = (
    "UrbanLayer looks up Chicago parcels and the Municipal Code of Chicago from public records. Order: "
    "find_parcel for any address (or screen_parcels for a list of up to 10), then get_parcel_profile with a PIN it "
    "returned, get_deep_analysis for what could be built there and how hard approval is, neighborhood_snapshot for "
    "the area around it, then search_code / get_code_section to quote the rules. Every result labels each fact as a "
    "record, a code rule, a calculation, an AI reading (ai_read: read from the code text by AI, not checked by a "
    "person) or an unknown: keep those apart in your answer, treat unknowns as unknown (never fill them in), repeat "
    "each warnings[].must_say line, cite the sources given with their sections, and never state a number that isn't "
    "in a result. A fact's moe is a survey estimate's 90% margin of error in the figure's own unit: give it with "
    "the figure. Results are a screening analysis, not a zoning determination: say so, and point to the City's "
    "Zoning Verification Letter for an official answer."
)

FIND_PARCEL_DESCRIPTION = (
    "Find the Chicago parcel (Cook County PIN) an address or PIN names. Call this first for any address. "
    "Returns identity.status: verified (one parcel), multiple (the address covers several lots; every candidate "
    "PIN is listed, and figures for one PIN describe that lot only), approximate (no parcel record matched; only "
    "a street point) or not_found. It does not check zoning, lot area, taxes or overlays."
)
SCREEN_DESCRIPTION = (
    "Screen a list of 1 to 10 Chicago addresses at once (about 2 s each): for each, the parcel identity "
    "(verified / multiple / approximate / not_found, with every candidate PIN), the zoning district, the "
    "district's floor area ratio and lot area per unit with their code sections, the lot area, and a unit count "
    "by lot area only. Use it to pick the few lots worth get_parcel_profile. Not for one address (use "
    "find_parcel) and not for more than 10 per call or 200 a day; a longer list belongs in Discovery on the site."
)
PROFILE_DESCRIPTION = (
    "One lot's Property Profile by PIN (never an address: call find_parcel first and pass one of its PINs). "
    "sections picks what comes back: zoning (district, FAR, height, lot area per unit, unit yield, ADU and TOD "
    "rules, each with its code section), lot (area, building, year built, stories, flags), overlays (historic, "
    "TOD, ARO, special districts, flood, environmental); also taxes, incentives, area (tract figures, transit, "
    "ward), comps and activity (violations, 311, permits, pending rezonings). Default: zoning, lot, overlays. A "
    "lot not looked up lately takes 15-40 s; past 40 s the result is status 'building' with retry_after_s: call "
    "again then. It does not check setbacks, parking beyond TOD relief, ground-floor use rules or the building code."
)
SEARCH_CODE_DESCRIPTION = (
    "Search the Municipal Code of Chicago text for the sections that best match a plain-words query, e.g. "
    "'residential on the ground floor in B3 districts'. Optional title filter ('17' = Zoning Ordinance, '14B' = "
    "Building Code) and limit (1-5, default 3). Returns excerpts with exact section numbers, cross-references, "
    "the code text's current-through date and any ordinance passed since that touches each section. status "
    "'unavailable' means the code couldn't be searched (not that nothing matched)."
)
DEEP_DESCRIPTION = (
    "One lot's Deep analysis by PIN (never an address: call find_parcel first): what could be built and how hard "
    "approval looks. sections: build (FAR and the floor area it allows, how much the building uses, unit yield, "
    "lot frontage and depth, setbacks and parking read by AI from the code (kind ai_read), the footprint inside "
    "those setbacks, adjoining districts), approval (UrbanLayer's approval-pathway reading and typical timeline, "
    "the signals for and against, planned development, landmark, ward and alderman, open violations, what the "
    "buyer must still check); also money (assessed and market value, tax, last sale, land value from vacant-land "
    "sales, nearby sales) and market (area sale prices by building type, new-construction price per sq ft, rents "
    "by bedroom). Default: build, approval. Takes 15-40 s for a lot not analyzed lately; past 40 s the result is "
    "status 'building' with retry_after_s: call again then. It doesn't return build costs, loan terms or cap rates "
    "(ask the user for theirs) and doesn't check the building code."
)
NEIGHBORHOOD_DESCRIPTION = (
    "The area around a Chicago address or PIN: the community area's population and income, the census tract's "
    "survey figures (income, home value, rent, owner-occupied share, vacancy, poverty, education) with margins of "
    "error, the nearest CTA rail and Metra stations, the nearest Divvy dock, traffic on the nearest counted street, "
    "the ward and alderman, and rents (by bedroom, the area's median, HUD's ZIP standard, the trend). Use it for "
    "'what's the neighborhood like' questions. Not about the lot itself (use get_parcel_profile) and no crime or "
    "311 counts."
)
CODE_SECTION_DESCRIPTION = (
    "The full text of one Municipal Code of Chicago section by number (e.g. '17-3-0403'), with its "
    "cross-references, the date the text is current through, and amended_since: ordinances City Council passed "
    "after that date that touch the section. A long section comes in parts: pass next_start as start for the rest."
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


def _reauth_result() -> CallToolResult:
    """The account can't be used through this connection any more: a tool error that asks the client to sign in
    again. ChatGPT reads ``_meta["mcp/www_authenticate"]`` for that (PRD §7); Claude gets the 401 on its next
    request, from the token check."""
    return CallToolResult(
        content=[TextContent(type="text", text="This connection to UrbanLayer needs signing in again.")],
        is_error=True, meta={"mcp/www_authenticate": [_www_authenticate(True).decode()]},
    )


def _limit_result(exc) -> CallToolResult:
    text = exc.message + (f" Try again in about {exc.retry_after_s} seconds." if exc.retry_after_s
                          and exc.retry_after_s < 3600 else "")
    return CallToolResult(content=[TextContent(type="text", text=text)], is_error=True)


def _one(units: int = 1, screened: int = 0):
    return lambda: (units, screened)


async def _run_tool(tool: str, body, *, cost=None, summary=None) -> CallToolResult:
    """Around one call: the account (allowlist, Pro), the limits (PRD §8), the MCP Socrata token, the call log
    (units, no arguments) and the size check. ``cost()`` gives (units, screened addresses) before the call runs
    and may raise ``BadInput``; ``body(ticket)`` returns the envelope and may lower ``ticket.units``."""
    from backend.retrieval.socrata import MCP_APP_TOKEN

    tok = get_access_token()
    user_id = tok.subject if tok else ""
    client_id = tok.client_id if tok else ""
    started = time.perf_counter()
    status, error_class, ticket = "error", None, None
    try:
        user = await effective_user(user_id) if user_id else None
        if not is_allowed(user):
            status = "refused"
            return _reauth_result()
        if not is_pro(user):
            status = "lapsed"
            return _lapsed_result()
        if tok and tok.claims and tok.claims.get("family"):
            await store.touch_family(tok.claims["family"])
        units, screened = (cost or _one())()
        ticket = await limits.begin(user_id, units=units, screened=screened)
        token = get_settings().mcp_socrata_app_token or None
        reset = MCP_APP_TOKEN.set(token)
        try:
            env: Envelope = await body(ticket)
        finally:
            MCP_APP_TOKEN.reset(reset)
        data = env.dump()
        text = (summary or fp.summary_text)(env)
        status = env.status
        if env.size(text) > MAX_CHARS:
            log.warning("mcp %s result over %d characters", tool, MAX_CHARS)
        return CallToolResult(content=[TextContent(type="text", text=text)], structured_content=data)
    except fp.BadInput as exc:
        status, error_class = "bad_input", "BadInput"
        if ticket is not None:
            ticket.units = 0
        return CallToolResult(content=[TextContent(type="text", text=str(exc))], is_error=True)
    except limits.LimitReached as exc:
        status, error_class = "limited", exc.code
        if ticket is not None:
            ticket.units = 0
        return _limit_result(exc)
    except Exception as exc:  # noqa: BLE001 — never a traceback to the client; the class is logged
        error_class = type(exc).__name__
        log.warning("mcp %s failed: %s", tool, error_class)
        return CallToolResult(content=[TextContent(type="text", text="UrbanLayer couldn't complete this lookup "
                                                                     "right now. Try again shortly.")],
                              is_error=True)
    finally:
        if ticket is not None:
            ticket.end()
        await store.log_call(user_id=user_id or "unknown", client_id=client_id or "unknown", tool=tool,
                             status=status, ms=int((time.perf_counter() - started) * 1000),
                             units=ticket.units if ticket is not None else 0, error_class=error_class)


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
        return await _run_tool("find_parcel", lambda _t: fp.find_parcel(address=address, pin=pin))

    @server.tool(
        name="screen_parcels",
        title="Screen up to 10 Chicago addresses",
        description=SCREEN_DESCRIPTION,
        annotations=ToolAnnotations(read_only_hint=True, open_world_hint=True),
    )
    async def screen_parcels(addresses: list[str]) -> Annotated[CallToolResult, Envelope]:
        """Screen a list of addresses."""
        def cost():
            n = len(screen.clean_addresses(addresses))
            return n * limits.UNIT_LOOKUP, n
        return await _run_tool("screen_parcels", lambda _t: screen.screen_parcels(addresses), cost=cost,
                               summary=screen.summary_text)

    @server.tool(
        name="get_parcel_profile",
        title="Get a Chicago lot's Property Profile",
        description=PROFILE_DESCRIPTION,
        annotations=ToolAnnotations(read_only_hint=True, open_world_hint=True),
    )
    async def get_parcel_profile(pin: str, sections: list[ProfileSection] | None = None
                                 ) -> Annotated[CallToolResult, Envelope]:
        """One lot's Profile by PIN."""
        tok = get_access_token()
        uid = tok.subject if tok else ""
        return await _run_tool(
            "get_parcel_profile",
            lambda t: profile.get_parcel_profile(pin, list(sections) if sections else None, user_id=uid, ticket=t),
            cost=lambda: (profile.estimate_units(pin), 0), summary=profile.summary_text)

    @server.tool(
        name="get_deep_analysis",
        title="Get a Chicago lot's Deep analysis",
        description=DEEP_DESCRIPTION,
        annotations=ToolAnnotations(read_only_hint=True, open_world_hint=True),
    )
    async def get_deep_analysis(pin: str, sections: list[DeepSection] | None = None
                                ) -> Annotated[CallToolResult, Envelope]:
        """One lot's Deep analysis by PIN."""
        tok = get_access_token()
        uid = tok.subject if tok else ""
        return await _run_tool(
            "get_deep_analysis",
            lambda t: deep.get_deep_analysis(pin, list(sections) if sections else None, user_id=uid, ticket=t),
            cost=lambda: (deep.estimate_units(pin), 0), summary=deep.summary_text)

    @server.tool(
        name="neighborhood_snapshot",
        title="Get a Chicago neighborhood snapshot",
        description=NEIGHBORHOOD_DESCRIPTION,
        annotations=ToolAnnotations(read_only_hint=True, open_world_hint=True),
    )
    async def neighborhood_snapshot(address: str | None = None, pin: str | None = None
                                    ) -> Annotated[CallToolResult, Envelope]:
        """The area around an address or PIN."""
        return await _run_tool("neighborhood_snapshot",
                               lambda _t: neighborhood.neighborhood_snapshot(address=address, pin=pin),
                               cost=_one(neighborhood.UNITS), summary=neighborhood.summary_text)

    @server.tool(
        name="search_code",
        title="Search the Chicago Municipal Code",
        description=SEARCH_CODE_DESCRIPTION,
        annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False),
    )
    async def search_code(query: str, title: str | None = None, limit: int = 3) -> Annotated[CallToolResult, Envelope]:
        """Search the Municipal Code text."""
        return await _run_tool("search_code", lambda _t: code.search_code(query, title, limit),
                               summary=code.summary_text)

    @server.tool(
        name="get_code_section",
        title="Get a Chicago Municipal Code section",
        description=CODE_SECTION_DESCRIPTION,
        annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False),
    )
    async def get_code_section(section_id: str, start: int = 0) -> Annotated[CallToolResult, Envelope]:
        """One Municipal Code section by number."""
        return await _run_tool("get_code_section", lambda _t: code.get_code_section(section_id, start),
                               summary=code.summary_text)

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
