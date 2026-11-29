"""Client ID Metadata Documents, fetched under a narrow policy (PRD §7, decision Item 139).

A CIMD client's ``client_id`` is an HTTPS URL; the authorization server fetches it and checks the document. That
fetch is a request our server makes to a URL a stranger chose, so it is restricted:

- only exact URLs on an allowlist (``MCP_CLIENT_IDS``; the defaults are the two published ones);
- HTTPS, no redirects followed;
- the host is resolved here, every address must be public (no private, loopback, link-local, multicast or
  reserved), and the connection goes to the checked address (TLS still verifies the hostname through SNI);
- 5 s for the whole fetch, 32 KB at most;
- a JSON object whose ``client_id`` equals its URL, with ``client_name`` and ``redirect_uris``;
- cached by the response's ``Cache-Control``, 24 h at most.

The display name on the consent page comes from the allowlist, never from the document.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import re
import socket
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

from backend.config import get_settings
from backend.connector import store

log = logging.getLogger(__name__)

FETCH_TIMEOUT_S = 5.0
MAX_BYTES = 32 * 1024
MAX_CACHE_S = 24 * 3600
DEFAULT_CACHE_S = 3600

CLAUDE_CODE = "https://claude.ai/oauth/claude-code-client-metadata"
CHATGPT = "https://chatgpt.com/oauth/client.json"

# Published client_id URLs (checked 2026-11-29). claude.ai's own hosted-app URL isn't published: Phase 0 records
# it from the refusal log line and it is added to MCP_CLIENT_IDS on the server.
DEFAULT_CLIENTS: dict[str, str] = {
    CLAUDE_CODE: "Claude Code",
    CHATGPT: "ChatGPT",
}
# Clients whose document may use loopback redirects on any port (RFC 8252). Only Claude Code, by design: any
# other client listing loopback is refused, whatever its document says.
LOOPBACK_CLIENTS = frozenset({CLAUDE_CODE})
_LOOPBACK_HOSTS = ("localhost", "127.0.0.1")
# The token endpoint authenticates no client (we advertise only "none"; PKCE binds the code). ChatGPT's published
# document declares private_key_jwt (checked 2026-11-29), so a document declaring it is accepted and treated as a
# public client: its client assertion, if sent, is logged and NOT verified (decision Item 143; Phase 0 records
# what ChatGPT actually sends). Anything else is refused.
ACCEPTED_AUTH_METHODS = frozenset({"none", "private_key_jwt"})


class ClientRejected(Exception):
    """invalid_client. ``reason`` goes to the log only; the caller shows one generic message."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Client:
    client_id: str
    name: str  # from the allowlist
    redirect_uris: tuple[str, ...]

    def redirect_allowed(self, uri: str) -> bool:
        return redirect_allowed(self, uri)


def allowlist() -> dict[str, str]:
    raw = (get_settings().mcp_client_ids or "").strip()
    if not raw:
        return dict(DEFAULT_CLIENTS)
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        log.error("MCP_CLIENT_IDS is not JSON; using the defaults")
        return dict(DEFAULT_CLIENTS)
    if not isinstance(parsed, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in parsed.items()):
        log.error("MCP_CLIENT_IDS must be a JSON object of URL -> name; using the defaults")
        return dict(DEFAULT_CLIENTS)
    return parsed


# --- Address checks ------------------------------------------------------------------------------------------


def _public(addr: str) -> bool:
    try:
        ip = ipaddress.ip_address(addr.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local
                                 or ip.is_private or ip.is_unspecified)


async def _resolve_public(host: str, port: int) -> str:
    """One public address for ``host``; refuses when ANY answer is non-public (a mixed answer is a rebinding
    tell). An IP literal is checked the same way."""
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, OSError) as exc:
        raise ClientRejected(f"dns_failed:{type(exc).__name__}") from exc
    addrs = [info[4][0] for info in infos]
    if not addrs:
        raise ClientRejected("dns_empty")
    if not all(_public(a) for a in addrs):
        raise ClientRejected("non_public_address")
    return addrs[0]


# --- The fetch -----------------------------------------------------------------------------------------------


async def _fetch(url: str, *, transport: httpx.AsyncBaseTransport | None = None) -> tuple[bytes, str | None]:
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or parts.fragment:
        raise ClientRejected("not_https_url")
    host = parts.hostname
    port = parts.port or 443
    ip = await _resolve_public(host, port)
    ip_host = f"[{ip}]" if ":" in ip else ip
    pinned = f"https://{ip_host}:{port}{parts.path or '/'}" + (f"?{parts.query}" if parts.query else "")
    headers = {"Host": host if port == 443 else f"{host}:{port}", "Accept": "application/json"}
    async with httpx.AsyncClient(follow_redirects=False, timeout=FETCH_TIMEOUT_S, transport=transport,
                                 trust_env=False) as client:
        # sni_hostname: TLS sends and verifies the real hostname while the socket goes to the checked address.
        async with client.stream("GET", pinned, headers=headers, extensions={"sni_hostname": host}) as resp:
            if resp.is_redirect or 300 <= resp.status_code < 400:
                raise ClientRejected("redirect")
            if resp.status_code != 200:
                raise ClientRejected(f"status_{resp.status_code}")
            declared = resp.headers.get("content-length")
            if declared and declared.isdigit() and int(declared) > MAX_BYTES:
                raise ClientRejected("too_large")
            body = bytearray()
            async for chunk in resp.aiter_bytes():
                body.extend(chunk)
                if len(body) > MAX_BYTES:
                    raise ClientRejected("too_large")
            return bytes(body), resp.headers.get("cache-control")


def cache_seconds(cache_control: str | None) -> int:
    if not cache_control:
        return DEFAULT_CACHE_S
    cc = cache_control.lower()
    if "no-store" in cc or "no-cache" in cc:
        return 0
    m = re.search(r"max-age\s*=\s*(\d+)", cc)
    if not m:
        return DEFAULT_CACHE_S
    return min(int(m.group(1)), MAX_CACHE_S)


def parse_document(url: str, raw: bytes | str) -> tuple[str, ...]:
    """The document's redirect URIs after the structural checks; raises ClientRejected."""
    try:
        doc = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ClientRejected("not_json") from exc
    if not isinstance(doc, dict):
        raise ClientRejected("not_object")
    if doc.get("client_id") != url:
        raise ClientRejected("client_id_mismatch")
    if not isinstance(doc.get("client_name"), str) or not doc["client_name"].strip():
        raise ClientRejected("no_client_name")
    uris = doc.get("redirect_uris")
    if not isinstance(uris, list) or not uris or not all(isinstance(u, str) and u for u in uris):
        raise ClientRejected("no_redirect_uris")
    method = doc.get("token_endpoint_auth_method", "none")
    if method not in ACCEPTED_AUTH_METHODS:
        raise ClientRejected("unsupported_auth_method")
    grants = doc.get("grant_types")
    if grants is not None and (not isinstance(grants, list) or "authorization_code" not in grants):
        raise ClientRejected("no_authorization_code_grant")
    return tuple(uris)


async def get_client(client_id: str | None, *, transport: httpx.AsyncBaseTransport | None = None) -> Client:
    """The checked client, from the cache or a restricted fetch. Raises ClientRejected."""
    if not client_id or not isinstance(client_id, str) or len(client_id) > 512:
        raise ClientRejected("missing")
    names = allowlist()
    if client_id not in names:
        # Logged in full: a client_id URL is a public client identifier, and Phase 0 records exactly these.
        log.warning("mcp unlisted client_id refused: %r", client_id)
        raise ClientRejected("not_allowlisted")
    cached = await store.cached_client(client_id)
    if cached is not None:
        return Client(client_id, names[client_id], parse_document(client_id, cached))
    try:
        raw, cache_control = await asyncio.wait_for(_fetch(client_id, transport=transport), FETCH_TIMEOUT_S)
    except ClientRejected:
        raise
    except asyncio.TimeoutError as exc:
        raise ClientRejected("timeout") from exc
    except httpx.HTTPError as exc:
        raise ClientRejected(f"fetch_failed:{type(exc).__name__}") from exc
    uris = parse_document(client_id, raw)
    ttl = cache_seconds(cache_control)
    if ttl > 0:
        await store.cache_client(client_id, raw.decode("utf-8"), ttl)
    log.info("mcp client metadata fetched client=%s redirects=%s cache_s=%d", client_id, list(uris), ttl)
    return Client(client_id, names[client_id], uris)


def _is_loopback(uri: str) -> tuple[str, str] | None:
    """(host, path) of an http loopback redirect, else None."""
    try:
        parts = urlsplit(uri)
        _ = parts.port  # raises on a malformed port
    except ValueError:
        return None
    if parts.scheme != "http" or parts.hostname not in _LOOPBACK_HOSTS or parts.username or parts.fragment:
        return None
    return parts.hostname, parts.path or "/"


def redirect_allowed(client: Client, uri: str | None) -> bool:
    """Exact match against the document. The one exception: a loopback redirect on any port, for a client on
    LOOPBACK_CLIENTS whose document lists the same loopback host and path."""
    if not uri or not isinstance(uri, str) or len(uri) > 2048:
        return False
    if uri in client.redirect_uris:
        return True
    lb = _is_loopback(uri)
    if lb is None or client.client_id not in LOOPBACK_CLIENTS:
        return False
    if urlsplit(uri).query:
        return False
    return any(_is_loopback(listed) == lb for listed in client.redirect_uris)
