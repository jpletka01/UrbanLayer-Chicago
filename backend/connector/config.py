"""The connector's fixed values and the few settings it reads (PRD §7 and §10).

Nothing here imports the ``mcp`` package: with ``MCP_ENABLED`` off, only this module and ``__init__`` are loaded,
and only to learn that the flag is off.
"""

from __future__ import annotations

from urllib.parse import urlsplit, urlunsplit

from backend.config import get_settings

SCOPE = "parcels.read"
# What the authorization server may grant. offline_access is accepted on a request (Claude appends it when the
# metadata lists it) and only ever means "a refresh token", which we issue anyway; tokens carry parcels.read.
SCOPES_SUPPORTED = (SCOPE, "offline_access")

CODE_TTL_S = 60
ACCESS_TTL_S = 3600
REFRESH_IDLE_TTL_S = 90 * 24 * 3600
# An authorization request parked while the visitor signs in (in memory; one worker in production).
PENDING_TTL_S = 15 * 60
# At most this many parked at once, for everyone (about 1 KB each): past it the oldest is dropped (Item 177).
PENDING_MAX = 2000


def public_origin() -> str:
    s = get_settings()
    return (s.mcp_public_url or s.frontend_url).rstrip("/")


def issuer() -> str:
    """The authorization server's issuer: the site's origin, no path (RFC 8414 / RFC 9207 compare it exactly)."""
    return public_origin()


def token_endpoint() -> str:
    return f"{public_origin()}/oauth/token"


def resource_url() -> str:
    """The canonical resource: exactly ``https://urbanlayerchicago.com/mcp`` in production."""
    return f"{public_origin()}/mcp"


def resource_metadata_url() -> str:
    return f"{public_origin()}/.well-known/oauth-protected-resource"


def allowed_user_ids() -> frozenset[str]:
    raw = get_settings().mcp_allowed_users or ""
    return frozenset(part.strip() for part in raw.split(",") if part.strip())


def normalize_resource(value: str | None) -> str | None:
    """The canonical form of a ``resource`` value, or None when it can't be ours.

    RFC 8707 / the MCP spec: scheme and host compare case-insensitively, a default port may be spelled or not,
    and a trailing slash on the path is tolerated (the SDK's own check strips it). No query or fragment."""
    if not value or not isinstance(value, str) or len(value) > 512:
        return None
    try:
        parts = urlsplit(value.strip())
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    if scheme not in ("https", "http") or not parts.hostname or parts.query or parts.fragment:
        return None
    if parts.username or parts.password:
        return None
    host = parts.hostname.lower()
    try:
        port = parts.port
    except ValueError:
        return None
    if port and not ((scheme == "https" and port == 443) or (scheme == "http" and port == 80)):
        host = f"{host}:{port}"
    path = parts.path.rstrip("/")
    return urlunsplit((scheme, host, path, "", ""))


def is_our_resource(value: str | None) -> bool:
    got = normalize_resource(value)
    return got is not None and got == normalize_resource(resource_url())
