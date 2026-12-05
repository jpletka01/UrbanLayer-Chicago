"""Codes, tokens, client keys, assertion ids and the call log in SQLite (schema v24-v25, ``db._migrate_v24/25``).

Secrets never touch the database in the clear: a code or token is 256 bits from ``secrets`` and only its SHA-256
hash is stored. The single-use and rotation rules are each one conditional statement, so two requests racing on
the same code or refresh token can't both win (one aiosqlite connection serializes statements; the condition
decides the race).
"""

from __future__ import annotations

import hashlib
import logging
import secrets
import time
from dataclasses import dataclass

from backend import db
from backend.connector.config import ACCESS_TTL_S, CODE_TTL_S, REFRESH_IDLE_TTL_S

log = logging.getLogger(__name__)


def new_secret() -> str:
    return secrets.token_urlsafe(32)  # 256 bits


def digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def _now() -> int:
    return int(time.time())


# --- Authorization codes -------------------------------------------------------------------------------------


async def save_code(*, user_id: str, client_id: str, redirect_uri: str, code_challenge: str, scope: str,
                    resource: str) -> str:
    code = new_secret()
    conn = db._get_db()
    await conn.execute(
        "INSERT INTO oauth_codes (code_hash, user_id, client_id, redirect_uri, code_challenge, scope, resource,"
        " expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (digest(code), user_id, client_id, redirect_uri, code_challenge, scope, resource, _now() + CODE_TTL_S),
    )
    await conn.commit()
    return code


async def consume_code(code: str) -> dict | None:
    """The code's row, deleted in the same statement: a second use finds nothing. Expired codes are returned
    too (the caller refuses them) and old rows are swept here."""
    conn = db._get_db()
    cur = await conn.execute("DELETE FROM oauth_codes WHERE code_hash = ? RETURNING *", (digest(code),))
    row = await cur.fetchone()
    await conn.execute("DELETE FROM oauth_codes WHERE expires_at < ?", (_now() - 3600,))
    await conn.commit()
    return dict(row) if row else None


# --- Tokens --------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class IssuedTokens:
    access_token: str
    refresh_token: str
    scope: str
    expires_in: int = ACCESS_TTL_S


AUTH_NONE = "none"
AUTH_PRIVATE_KEY_JWT = "private_key_jwt"


async def _insert_pair(conn, *, access: str, refresh: str, family: str, user_id: str, client_id: str, scope: str,
                       resource: str, auth_method: str) -> None:
    now = _now()
    for secret, kind, ttl in ((access, "access", ACCESS_TTL_S), (refresh, "refresh", REFRESH_IDLE_TTL_S)):
        await conn.execute(
            "INSERT INTO oauth_tokens (token_hash, kind, family, user_id, client_id, scope, resource, created_at,"
            " expires_at, auth_method) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (digest(secret), kind, family, user_id, client_id, scope, resource, now, now + ttl, auth_method),
        )


async def issue_new_family(*, user_id: str, client_id: str, scope: str, resource: str,
                           auth_method: str = AUTH_NONE) -> IssuedTokens:
    """``auth_method`` is how the client authenticated on this request: "private_key_jwt" (a verified assertion)
    or "none". The family remembers it (Item 148)."""
    conn = db._get_db()
    access, refresh = new_secret(), new_secret()
    await _insert_pair(conn, access=access, refresh=refresh, family=secrets.token_hex(16), user_id=user_id,
                       client_id=client_id, scope=scope, resource=resource, auth_method=auth_method)
    await conn.commit()
    return IssuedTokens(access, refresh, scope)


class RefreshRefused(Exception):
    """invalid_grant. ``reuse`` is True when the token had already been exchanged (its family is now revoked)."""

    def __init__(self, reason: str, *, reuse: bool = False):
        super().__init__(reason)
        self.reason = reason
        self.reuse = reuse


async def rotate_refresh(refresh_token: str, *, client_id: str, resource: str,
                         auth_method: str = AUTH_NONE) -> IssuedTokens:
    """Exchange a refresh token for a new pair, strictly once (PRD §7: no grace window).

    One conditional update decides it: ``state='rotated'`` only where the row is still active. A token found
    already rotated (or that loses a race to rotate) is reuse: the whole family is revoked and the attempt
    logged, with whether the successor was ever used.

    No downgrade (Item 148): a family that has used a verified client assertion refuses a refresh without one
    (``assertion_required``, nothing rotated or revoked); a family without one moves up when one arrives."""
    conn = db._get_db()
    h = digest(refresh_token)
    cur = await conn.execute("SELECT * FROM oauth_tokens WHERE token_hash = ? AND kind = 'refresh'", (h,))
    row = await cur.fetchone()
    if row is None:
        raise RefreshRefused("unknown")
    row = dict(row)
    if row["client_id"] != client_id:
        raise RefreshRefused("client_mismatch")
    if row["state"] == "revoked":
        raise RefreshRefused("revoked")
    if row["state"] == "rotated":
        await _reuse(conn, row)
        raise RefreshRefused("reused", reuse=True)
    if row["expires_at"] < _now():
        raise RefreshRefused("expired")
    if row["resource"] != resource:
        raise RefreshRefused("resource_mismatch")
    family_method = row.get("auth_method") or AUTH_NONE
    if family_method == AUTH_PRIVATE_KEY_JWT and auth_method != AUTH_PRIVATE_KEY_JWT:
        raise RefreshRefused("assertion_required")
    next_method = AUTH_PRIVATE_KEY_JWT if AUTH_PRIVATE_KEY_JWT in (family_method, auth_method) else AUTH_NONE

    access, refresh = new_secret(), new_secret()
    upd = await conn.execute(
        "UPDATE oauth_tokens SET state = 'rotated', successor = ?, last_used_at = ? "
        "WHERE token_hash = ? AND state = 'active'",
        (digest(refresh), _now(), h),
    )
    if upd.rowcount != 1:
        # Another request rotated it between our read and this update: the same reuse rule applies.
        cur = await conn.execute("SELECT * FROM oauth_tokens WHERE token_hash = ?", (h,))
        latest = await cur.fetchone()
        await _reuse(conn, dict(latest) if latest else row)
        raise RefreshRefused("reused", reuse=True)
    await _insert_pair(conn, access=access, refresh=refresh, family=row["family"], user_id=row["user_id"],
                       client_id=client_id, scope=row["scope"], resource=row["resource"], auth_method=next_method)
    # The shared connection lets another request's statements run between the rotation above and these inserts.
    # A revoke that landed there (reuse, Revoke in Settings, account deletion) missed the new pair, so look
    # again: a family with any revoked row is dead, and the new pair goes with it. A revoke after this point
    # covers the new rows anyway, since they are already in the table.
    cur = await conn.execute("SELECT 1 FROM oauth_tokens WHERE family = ? AND state = 'revoked' LIMIT 1",
                             (row["family"],))
    if await cur.fetchone() is not None:
        await conn.execute("UPDATE oauth_tokens SET state = 'revoked' WHERE family = ?", (row["family"],))
        await conn.commit()
        raise RefreshRefused("revoked")
    await conn.commit()
    return IssuedTokens(access, refresh, row["scope"])


async def _reuse(conn, row: dict) -> None:
    successor_used = None
    if row.get("successor"):
        cur = await conn.execute("SELECT state, last_used_at FROM oauth_tokens WHERE token_hash = ?",
                                 (row["successor"],))
        s = await cur.fetchone()
        successor_used = bool(s and (s["state"] != "active" or s["last_used_at"]))
    await conn.execute("UPDATE oauth_tokens SET state = 'revoked' WHERE family = ?", (row["family"],))
    await conn.commit()
    # No token, no user detail beyond the account id: the family id ties the event to the connection.
    log.warning("mcp refresh_reuse family=%s client=%s successor_used=%s", row["family"], row["client_id"],
                successor_used)


async def revoke_token(token: str, *, client_id: str | None) -> bool:
    """RFC 7009: revoke the token's whole family. Unknown tokens and another client's tokens change nothing
    (the endpoint answers the same either way)."""
    conn = db._get_db()
    cur = await conn.execute("SELECT family, client_id FROM oauth_tokens WHERE token_hash = ?", (digest(token),))
    row = await cur.fetchone()
    if row is None or (client_id and row["client_id"] != client_id):
        return False
    await conn.execute("UPDATE oauth_tokens SET state = 'revoked' WHERE family = ?", (row["family"],))
    await conn.commit()
    return True


async def revoke_user(user_id: str) -> int:
    conn = db._get_db()
    cur = await conn.execute("UPDATE oauth_tokens SET state = 'revoked' WHERE user_id = ? AND state != 'revoked'",
                             (user_id,))
    await conn.commit()
    return cur.rowcount


async def access_token_row(token: str) -> dict | None:
    """The row of an active, unexpired access token; None for anything else."""
    conn = db._get_db()
    cur = await conn.execute(
        "SELECT * FROM oauth_tokens WHERE token_hash = ? AND kind = 'access' AND state = 'active' "
        "AND expires_at > ?",
        (digest(token), _now()),
    )
    row = await cur.fetchone()
    return dict(row) if row else None


async def touch_family(family: str) -> None:
    """``last_used_at`` on the connection's current access token rows (for Settings → Connected apps)."""
    conn = db._get_db()
    await conn.execute("UPDATE oauth_tokens SET last_used_at = ? WHERE family = ? AND kind = 'access'",
                       (_now(), family))
    await conn.commit()


# --- Client metadata cache -----------------------------------------------------------------------------------


async def cached_client(client_id: str) -> str | None:
    conn = db._get_db()
    cur = await conn.execute("SELECT document FROM oauth_client_cache WHERE client_id = ? AND expires_at > ?",
                             (client_id, _now()))
    row = await cur.fetchone()
    return row["document"] if row else None


async def cache_client(client_id: str, document: str, ttl_s: int) -> None:
    conn = db._get_db()
    now = _now()
    await conn.execute(
        "INSERT INTO oauth_client_cache (client_id, document, fetched_at, expires_at) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(client_id) DO UPDATE SET document = excluded.document, fetched_at = excluded.fetched_at, "
        "expires_at = excluded.expires_at",
        (client_id, document, now, now + ttl_s),
    )
    await conn.commit()


async def cached_jwks(client_id: str) -> dict | None:
    """The last key set fetched for the client, fresh or not: ``{jwks, fetched_at, expires_at}``. The caller
    decides whether a stale one may still be used (``cimd.JWKS_FALLBACK_S``)."""
    conn = db._get_db()
    cur = await conn.execute("SELECT jwks, fetched_at, expires_at FROM oauth_jwks_cache WHERE client_id = ?",
                             (client_id,))
    row = await cur.fetchone()
    return dict(row) if row else None


async def cache_jwks(client_id: str, jwks: str, ttl_s: int) -> None:
    conn = db._get_db()
    now = _now()
    await conn.execute(
        "INSERT INTO oauth_jwks_cache (client_id, jwks, fetched_at, expires_at) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(client_id) DO UPDATE SET jwks = excluded.jwks, fetched_at = excluded.fetched_at, "
        "expires_at = excluded.expires_at",
        (client_id, jwks, now, now + max(ttl_s, 0)),
    )
    await conn.commit()


# --- Client assertion ids (single use, Item 148) -------------------------------------------------------------


async def use_jti(client_id: str, jti: str, expires_at: int) -> bool:
    """Record an assertion's ``jti`` until it expires. False when the client already used it (a replay). One
    insert decides it, so two requests racing with the same assertion can't both pass. Stored as a hash."""
    conn = db._get_db()
    now = _now()
    await conn.execute("DELETE FROM oauth_assertion_jti WHERE expires_at < ?", (now,))
    cur = await conn.execute(
        "INSERT OR IGNORE INTO oauth_assertion_jti (client_id, jti_hash, expires_at) VALUES (?, ?, ?)",
        (client_id, digest(jti), expires_at),
    )
    await conn.commit()
    return cur.rowcount == 1


# --- Call log ------------------------------------------------------------------------------------------------


async def log_call(*, user_id: str, client_id: str, tool: str, status: str, ms: int, units: int = 1,
                   error_class: str | None = None) -> None:
    """One row per tool call: who, which client, which tool, how it ended. Never the arguments."""
    try:
        conn = db._get_db()
        await conn.execute(
            "INSERT INTO mcp_calls (user_id, client_id, tool, status, ms, units, error_class, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (user_id, client_id, tool, status, ms, units, error_class, _now()),
        )
        await conn.commit()
    except Exception as exc:  # noqa: BLE001 — telemetry never fails a call
        log.warning("mcp call log write failed: %s", type(exc).__name__)
        return
    await _prune_calls_daily()


CALLS_KEEP_S = 90 * 24 * 3600
PRUNE_EVERY_S = 24 * 3600
_next_prune = 0.0  # monotonic time of the next prune; 0 = on the first logged call after a restart


async def _prune_calls_daily() -> None:
    """Prune from the call logger, at most once a day. Not at startup: the connector's startup handler runs
    before main's opens the database (it is registered first), so a prune there always failed."""
    global _next_prune
    now = time.monotonic()
    if now < _next_prune:
        return
    _next_prune = now + PRUNE_EVERY_S
    try:
        pruned = await prune_calls()
        if pruned:
            log.info("MCP call log: %d rows past 90 days deleted", pruned)
    except Exception as exc:  # noqa: BLE001 — the log's upkeep never fails a call
        log.warning("MCP call log prune failed: %s", type(exc).__name__)


async def prune_calls() -> int:
    """Call log rows are kept 90 days (PRD §9). Run at startup; one worker, one deploy a day at most."""
    conn = db._get_db()
    cur = await conn.execute("DELETE FROM mcp_calls WHERE created_at < ?", (_now() - CALLS_KEEP_S,))
    await conn.commit()
    return cur.rowcount
