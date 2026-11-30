"""The account-facing half of the connector (PRD §4, decision Items 154-158): what the site's own pages ask.

- ``GET /api/connector``: the URL to paste and whether this visitor may connect. The site shows ``/connect``,
  Settings → Connected apps and the privacy page's section only when this answers (it 404s with the flag off).
- ``GET /api/connector/connections``: the signed-in account's connections, one row per token family.
- ``DELETE /api/connector/connections/{family}``: revoke one. The next MCP call with any of its tokens is a 401.

Registered by ``install()`` only, so with ``MCP_ENABLED`` off none of these exist (404). Cookie-authenticated
like the rest of the site (the DELETE goes through the site's CSRF check). Every statement is scoped
``WHERE user_id = ?``: another account's family answers 404, never 403, so family ids can't be probed. Nothing
here imports the ``mcp`` package.
"""

from __future__ import annotations

import re
import time
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request

from backend import auth, db
from backend.connector import cimd, config

router = APIRouter(prefix="/api/connector", tags=["connector"])

_FAMILY_RE = re.compile(r"^[0-9a-f]{32}$")


def _client_name(client_id: str) -> str:
    """The allowlist's name (never the client's own metadata); a client taken off the list since shows its host."""
    name = cimd.allowlist().get(client_id)
    if name:
        return name
    return urlsplit(client_id).hostname or client_id


@router.get("")
async def status(request: Request) -> dict:
    user = await auth.get_current_user(request)
    allowed = bool(user) and user["id"] in config.allowed_user_ids()
    return {
        "url": config.resource_url(),
        "signed_in": user is not None,
        "allowed": allowed,
        "pro": bool(user) and user.get("tier") in ("premium", "admin"),
    }


async def list_connections(user_id: str) -> list[dict]:
    """Live connections: a family with an active refresh token that hasn't expired. A revoked, reused or expired
    family is gone, so it isn't listed."""
    now = int(time.time())
    cur = await db._get_db().execute(
        "SELECT family, client_id, MIN(created_at) AS connected_at, MAX(last_used_at) AS last_used_at,"
        " SUM(CASE WHEN kind = 'refresh' AND state = 'active' AND expires_at > ? THEN 1 ELSE 0 END) AS live"
        " FROM oauth_tokens WHERE user_id = ? GROUP BY family, client_id",
        (now, user_id),
    )
    rows = [dict(r) for r in await cur.fetchall()]
    out = [
        {"id": r["family"], "client": _client_name(r["client_id"]), "connected_at": r["connected_at"],
         "last_used_at": r["last_used_at"]}
        for r in rows if r["live"]
    ]
    out.sort(key=lambda r: r["connected_at"], reverse=True)
    return out


async def revoke_connection(user_id: str, family: str) -> bool:
    """Revoke one of the account's own families. False when it isn't theirs, doesn't exist or is already gone."""
    conn = db._get_db()
    cur = await conn.execute(
        "UPDATE oauth_tokens SET state = 'revoked' WHERE family = ? AND user_id = ? AND state != 'revoked'",
        (family, user_id),
    )
    await conn.commit()
    return cur.rowcount > 0


@router.get("/connections")
async def connections(user: dict = Depends(auth.require_auth)) -> dict:
    return {"connections": await list_connections(user["id"])}


@router.delete("/connections/{family}")
async def revoke(family: str, user: dict = Depends(auth.require_auth)) -> dict:
    if not _FAMILY_RE.match(family) or not await revoke_connection(user["id"], family):
        raise HTTPException(status_code=404, detail="Not found")
    return {"ok": True}
