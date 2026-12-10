"""SQLite persistence layer for conversations and messages."""

from __future__ import annotations

import json
import logging
import secrets
import time
from pathlib import Path
from typing import Any

import aiosqlite

from backend.config import get_settings

log = logging.getLogger(__name__)

_db: aiosqlite.Connection | None = None

_SCHEMA_VERSION = 26

_SCHEMA = """\
CREATE TABLE IF NOT EXISTS conversations (
    id          TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    created_at  INTEGER NOT NULL,
    updated_at  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role            TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
    content         TEXT NOT NULL,
    context_json    TEXT,
    plan_json       TEXT,
    map_data_json   TEXT,
    map_fetched_at  INTEGER,
    position        INTEGER NOT NULL,
    created_at      INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id, position);

CREATE TABLE IF NOT EXISTS uploads (
    id              TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    filename        TEXT NOT NULL,
    mime_type       TEXT,
    size_bytes      INTEGER,
    storage_path    TEXT,
    created_at      INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_uploads_conv ON uploads(conversation_id);

CREATE TABLE IF NOT EXISTS schema_version (version INTEGER PRIMARY KEY);
"""

_SCHEMA_V2 = """\
CREATE TABLE IF NOT EXISTS llm_calls (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    request_group       TEXT NOT NULL,
    conversation_id     TEXT,
    phase               TEXT NOT NULL,
    model               TEXT NOT NULL,
    input_tokens        INTEGER NOT NULL,
    output_tokens       INTEGER NOT NULL,
    cache_read_tokens   INTEGER NOT NULL DEFAULT 0,
    cache_create_tokens INTEGER NOT NULL DEFAULT 0,
    duration_ms         INTEGER NOT NULL,
    status              TEXT NOT NULL DEFAULT 'ok'
        CHECK(status IN ('ok', 'error')),
    error_message       TEXT,
    created_at          INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_llm_calls_created ON llm_calls(created_at);
CREATE INDEX IF NOT EXISTS idx_llm_calls_group ON llm_calls(request_group);

CREATE TABLE IF NOT EXISTS request_logs (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    request_group       TEXT NOT NULL UNIQUE,
    conversation_id     TEXT,
    user_message        TEXT NOT NULL,
    intent              TEXT,
    community_area      INTEGER,
    community_area_name TEXT,
    sources             TEXT,
    total_duration_ms   INTEGER NOT NULL,
    status              TEXT NOT NULL DEFAULT 'ok',
    error_message       TEXT,
    created_at          INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_request_logs_created ON request_logs(created_at);
"""

_SCHEMA_V4 = """\
CREATE TABLE IF NOT EXISTS users (
    id          TEXT PRIMARY KEY,
    email       TEXT NOT NULL UNIQUE,
    name        TEXT NOT NULL,
    picture_url TEXT,
    google_id   TEXT NOT NULL UNIQUE,
    tier        TEXT NOT NULL DEFAULT 'free'
        CHECK(tier IN ('free', 'premium', 'admin')),
    created_at  INTEGER NOT NULL,
    updated_at  INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_users_google_id ON users(google_id);
CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);

CREATE TABLE IF NOT EXISTS refresh_tokens (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash  TEXT NOT NULL UNIQUE,
    expires_at  INTEGER NOT NULL,
    revoked     INTEGER NOT NULL DEFAULT 0,
    created_at  INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_refresh_tokens_hash ON refresh_tokens(token_hash);
CREATE INDEX IF NOT EXISTS idx_refresh_tokens_user ON refresh_tokens(user_id);
"""


_SCHEMA_V6 = """\
CREATE TABLE IF NOT EXISTS conversation_shares (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    token           TEXT NOT NULL UNIQUE,
    created_by      TEXT,
    created_at      INTEGER NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_shares_token ON conversation_shares(token);
CREATE INDEX IF NOT EXISTS idx_shares_conv ON conversation_shares(conversation_id);
"""


async def _migrate_v12(db: aiosqlite.Connection) -> None:
    """Rebuild report_purchases with a nullable user_id (ON DELETE SET NULL).

    Account deletion must not destroy purchase records — Stripe holds the
    canonical financial trail, but admin revenue metrics read these rows.
    The v9 table pinned user_id NOT NULL ON DELETE CASCADE, so deleting a
    user row would silently drop their purchases; SET NULL turns the same
    delete into an automatic tombstone.
    """
    cur = await db.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='report_purchases'"
    )
    row = await cur.fetchone()
    if row and "ON DELETE SET NULL" in (row[0] or ""):
        return
    await db.executescript("""\
CREATE TABLE report_purchases_v12 (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id               TEXT REFERENCES users(id) ON DELETE SET NULL,
    stripe_session_id     TEXT UNIQUE,
    stripe_payment_intent TEXT,
    address               TEXT,
    lat                   REAL NOT NULL,
    lon                   REAL NOT NULL,
    amount_cents          INTEGER NOT NULL DEFAULT 2500,
    status                TEXT NOT NULL DEFAULT 'pending'
        CHECK(status IN ('pending', 'completed', 'refunded')),
    created_at            INTEGER NOT NULL,
    completed_at          INTEGER,
    pin                   TEXT
);
INSERT INTO report_purchases_v12
    (id, user_id, stripe_session_id, stripe_payment_intent, address, lat, lon,
     amount_cents, status, created_at, completed_at, pin)
  SELECT id, user_id, stripe_session_id, stripe_payment_intent, address, lat, lon,
         amount_cents, status, created_at, completed_at, pin
  FROM report_purchases;
DROP TABLE report_purchases;
ALTER TABLE report_purchases_v12 RENAME TO report_purchases;
CREATE INDEX IF NOT EXISTS idx_rp_user ON report_purchases(user_id);
CREATE INDEX IF NOT EXISTS idx_rp_location ON report_purchases(user_id, lat, lon);
CREATE INDEX IF NOT EXISTS idx_rp_session ON report_purchases(stripe_session_id);
CREATE INDEX IF NOT EXISTS idx_rp_user_pin ON report_purchases(user_id, pin);
""")


async def _migrate_v13(db: aiosqlite.Connection) -> None:
    """Newsletter subscribers — the owned email channel. One row per email;
    source records which surface captured it (footer, scorecard, …)."""
    await db.executescript("""
CREATE TABLE IF NOT EXISTS subscribers (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    email      TEXT NOT NULL UNIQUE,
    source     TEXT,
    created_at INTEGER NOT NULL
);
""")


async def _migrate_v14(db: aiosqlite.Connection) -> None:
    """Early-adopter vouchers: time-boxed complimentary premium.

    users.premium_until (epoch ms) grants premium while in the future —
    deliberately a separate column from tier, so Stripe webhooks (which write
    tier) can never clobber a comp grant and expiry needs no revocation job.
    """
    cur = await db.execute("PRAGMA table_info(users)")
    cols = {row[1] for row in await cur.fetchall()}
    if "premium_until" not in cols:
        await db.execute("ALTER TABLE users ADD COLUMN premium_until INTEGER")
    await db.executescript("""\
CREATE TABLE IF NOT EXISTS vouchers (
    code            TEXT PRIMARY KEY,
    label           TEXT,
    duration_days   INTEGER NOT NULL,
    max_redemptions INTEGER NOT NULL DEFAULT 1,
    disabled        INTEGER NOT NULL DEFAULT 0,
    created_at      INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS voucher_redemptions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    voucher_code TEXT NOT NULL REFERENCES vouchers(code),
    user_id      TEXT NOT NULL,
    redeemed_at  INTEGER NOT NULL,
    UNIQUE(voucher_code, user_id)
);

CREATE INDEX IF NOT EXISTS idx_vr_code ON voucher_redemptions(voucher_code);
""")


async def _migrate_v15(db: aiosqlite.Connection) -> None:
    """Fact snapshots and rendered reports (WS6 M8).

    messages.facts_json: what an answer rested on (data_health/facts.py), written server-side when the
    message is stored. report_renders: one row per report render (facts + data dates; the PDF itself only for
    a purchase's ORIGINAL, stored once). The partial unique index makes "the original is stored once" a
    database rule, not a code convention. Both foreign keys SET NULL so an account deletion (which removes the
    user's PDFs and render rows explicitly) can never be blocked by, or cascade into, the purchase ledger.
    """
    cur = await db.execute("PRAGMA table_info(messages)")
    cols = {row[1] for row in await cur.fetchall()}
    if "facts_json" not in cols:
        await db.execute("ALTER TABLE messages ADD COLUMN facts_json TEXT")
    await db.executescript("""\
CREATE TABLE IF NOT EXISTS report_renders (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    purchase_id   INTEGER REFERENCES report_purchases(id) ON DELETE SET NULL,
    user_id       TEXT REFERENCES users(id) ON DELETE SET NULL,
    pin           TEXT,
    lat           REAL,
    lon           REAL,
    kind          TEXT NOT NULL CHECK (kind IN ('original', 'updated')),
    rendered_at   INTEGER NOT NULL,
    facts_json    TEXT NOT NULL,
    vintages_json TEXT,
    pdf_path      TEXT,
    pdf_sha256    TEXT,
    pdf_bytes     INTEGER,
    language      TEXT NOT NULL DEFAULT 'en'
);

CREATE INDEX IF NOT EXISTS idx_rr_purchase ON report_renders(purchase_id, kind);
CREATE INDEX IF NOT EXISTS idx_rr_user ON report_renders(user_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_rr_one_original
    ON report_renders(purchase_id) WHERE kind = 'original' AND purchase_id IS NOT NULL;
""")


async def _migrate_v16(db: aiosqlite.Connection) -> None:
    """The "since then" cache (WS6 M9): today's facts for a parcel, one row per (parcel, UTC day), so a crowd
    opening a shared link costs one lookup. Rebuildable; never the source of an answer's own facts."""
    await db.executescript("""\
CREATE TABLE IF NOT EXISTS fact_checks (
    check_key    TEXT NOT NULL,
    day          TEXT NOT NULL,
    current_json TEXT NOT NULL,
    created_at   INTEGER NOT NULL,
    PRIMARY KEY (check_key, day)
);
""")


async def _migrate_v17(db: aiosqlite.Connection) -> None:
    """Saved (Phase 9, decision Item 119): a user's saved lots, each with a private note and the "since then"
    baseline the server took for it, and saved Discovery searches with the matches they had when saved.
    Both cascade with the user row; ``backend/saved.py`` owns every read and write."""
    await db.executescript("""\
CREATE TABLE IF NOT EXISTS saved_lots (
    id            TEXT PRIMARY KEY,
    user_id       TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    lot_key       TEXT NOT NULL,
    pin           TEXT,
    address       TEXT NOT NULL,
    lat           REAL NOT NULL,
    lon           REAL NOT NULL,
    display_json  TEXT NOT NULL DEFAULT '{}',
    note          TEXT NOT NULL DEFAULT '',
    snapshot_json TEXT,
    saved_at      INTEGER NOT NULL,
    updated_at    INTEGER NOT NULL,
    UNIQUE (user_id, lot_key)
);
CREATE INDEX IF NOT EXISTS idx_saved_lots_user ON saved_lots(user_id, saved_at);

CREATE TABLE IF NOT EXISTS saved_searches (
    id            TEXT PRIMARY KEY,
    user_id       TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name          TEXT NOT NULL,
    draft_json    TEXT NOT NULL,
    request_json  TEXT NOT NULL,
    cqs_json      TEXT NOT NULL,
    data_version  TEXT NOT NULL,
    match_count   INTEGER NOT NULL,
    match_pins_gz BLOB,
    saved_at      INTEGER NOT NULL,
    seen_at       INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_saved_searches_user ON saved_searches(user_id, saved_at);
""")


_LLM_CALLS_COLUMNS = (
    "id, request_group, conversation_id, phase, model, input_tokens, output_tokens, cache_read_tokens, "
    "cache_create_tokens, duration_ms, status, error_message, created_at, user_id"
)


async def _migrate_v18(db: aiosqlite.Connection) -> None:
    """Quotas (Phase 9, decision Item 120): ``usage_counters``, one row per subject per period (``user:<id>`` per
    Chicago month, ``anon:<id>`` for all time, ``ip:<bucket>`` per day), counts only. And ``llm_calls`` loses its
    CHECK on ``phase``: the clarification translation logged ``phase="translation"``, the CHECK rejected it, and
    that spend never reached the daily cap. SQLite can't drop a CHECK, so the table is rebuilt in place."""
    await db.executescript("""\
CREATE TABLE IF NOT EXISTS usage_counters (
    subject     TEXT NOT NULL,
    period      TEXT NOT NULL,
    used        INTEGER NOT NULL DEFAULT 0,
    updated_at  INTEGER NOT NULL,
    PRIMARY KEY (subject, period)
);
CREATE INDEX IF NOT EXISTS idx_usage_updated ON usage_counters(updated_at);
""")
    cur = await db.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'llm_calls'")
    row = await cur.fetchone()
    if row and "CHECK(phase" in (row[0] or "").replace(" ", "").replace("CHECK(phaseIN", "CHECK(phase"):
        cur = await db.execute("PRAGMA table_info(llm_calls)")
        cols = {r[1] for r in await cur.fetchall()}
        if "user_id" not in cols:
            await db.execute("ALTER TABLE llm_calls ADD COLUMN user_id TEXT")
        await db.executescript(f"""\
CREATE TABLE llm_calls_v18 (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    request_group       TEXT NOT NULL,
    conversation_id     TEXT,
    phase               TEXT NOT NULL,
    model               TEXT NOT NULL,
    input_tokens        INTEGER NOT NULL,
    output_tokens       INTEGER NOT NULL,
    cache_read_tokens   INTEGER NOT NULL DEFAULT 0,
    cache_create_tokens INTEGER NOT NULL DEFAULT 0,
    duration_ms         INTEGER NOT NULL,
    status              TEXT NOT NULL DEFAULT 'ok' CHECK(status IN ('ok', 'error')),
    error_message       TEXT,
    created_at          INTEGER NOT NULL,
    user_id             TEXT
);
INSERT INTO llm_calls_v18 ({_LLM_CALLS_COLUMNS}) SELECT {_LLM_CALLS_COLUMNS} FROM llm_calls;
DROP TABLE llm_calls;
ALTER TABLE llm_calls_v18 RENAME TO llm_calls;
CREATE INDEX IF NOT EXISTS idx_llm_calls_created ON llm_calls(created_at);
CREATE INDEX IF NOT EXISTS idx_llm_calls_group ON llm_calls(request_group);
CREATE INDEX IF NOT EXISTS idx_llm_calls_user ON llm_calls(user_id, created_at);
""")


_USERS_COLUMNS = (
    "id, email, name, picture_url, google_id, tier, created_at, updated_at, "
    "stripe_customer_id, stripe_subscription_id, premium_until"
)


async def _migrate_v19(db: aiosqlite.Connection) -> None:
    """Identity (Phase 9, decision Item 121): an account is reached only through a provider identity
    ``(provider, subject)`` in ``identities``; email is never a key. ``users`` is rebuilt so ``email`` is
    nullable and not unique (the same address from Google and Microsoft is two accounts unless the person links
    them; Apple may give none) and ``google_id`` nullable (kept for old code paths). Every ``google_id`` becomes
    a ``google`` identity. ``users.id`` never changes, so sessions, Saved, quotas and purchases are untouched.

    SQLite can't drop a UNIQUE or NOT NULL, so the table is rebuilt in place with foreign keys off (a DROP with
    them on would cascade-delete every child row), then checked."""
    cur = await db.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'users'")
    row = await cur.fetchone()
    users_sql = (row[0] if row else "") or ""
    await db.commit()
    if "email       TEXT NOT NULL UNIQUE" in users_sql or "google_id   TEXT NOT NULL UNIQUE" in users_sql:
        cur = await db.execute("PRAGMA table_info(users)")
        cols = {r[1] for r in await cur.fetchall()}
        for col in ("stripe_customer_id", "stripe_subscription_id", "premium_until"):
            if col not in cols:
                kind = "INTEGER" if col == "premium_until" else "TEXT"
                await db.execute(f"ALTER TABLE users ADD COLUMN {col} {kind}")
        await db.commit()
        await db.execute("PRAGMA foreign_keys=OFF")
        try:
            await db.executescript(f"""\
BEGIN;
CREATE TABLE users_v19 (
    id                      TEXT PRIMARY KEY,
    email                   TEXT,
    name                    TEXT NOT NULL DEFAULT '',
    picture_url             TEXT,
    google_id               TEXT UNIQUE,
    tier                    TEXT NOT NULL DEFAULT 'free'
        CHECK(tier IN ('free', 'premium', 'admin')),
    created_at              INTEGER NOT NULL,
    updated_at              INTEGER NOT NULL,
    stripe_customer_id      TEXT,
    stripe_subscription_id  TEXT,
    premium_until           INTEGER
);
INSERT INTO users_v19 ({_USERS_COLUMNS}) SELECT {_USERS_COLUMNS} FROM users;
DROP TABLE users;
ALTER TABLE users_v19 RENAME TO users;
CREATE INDEX IF NOT EXISTS idx_users_google_id ON users(google_id);
CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);
COMMIT;
""")
            cur = await db.execute("PRAGMA foreign_key_check")
            broken = await cur.fetchall()
            if broken:
                raise RuntimeError(f"users rebuild left {len(broken)} broken foreign keys")
        finally:
            await db.execute("PRAGMA foreign_keys=ON")
    await db.executescript("""\
CREATE TABLE IF NOT EXISTS identities (
    provider        TEXT NOT NULL,
    subject         TEXT NOT NULL,
    user_id         TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    tenant          TEXT,
    email           TEXT,
    email_verified  INTEGER NOT NULL DEFAULT 0,
    private_email   INTEGER NOT NULL DEFAULT 0,
    created_at      INTEGER NOT NULL,
    last_used_at    INTEGER NOT NULL,
    PRIMARY KEY (provider, subject),
    UNIQUE (user_id, provider)
);
CREATE INDEX IF NOT EXISTS idx_identities_user ON identities(user_id);
CREATE INDEX IF NOT EXISTS idx_identities_email ON identities(email);
INSERT OR IGNORE INTO identities
    (provider, subject, user_id, email, email_verified, private_email, created_at, last_used_at)
    SELECT 'google', google_id, id, email, 0, 0, created_at, updated_at
    FROM users WHERE google_id IS NOT NULL AND google_id != '';
""")


async def _migrate_v11(db: aiosqlite.Connection) -> None:
    """Add nullable pin column to report_purchases — entitlement keys on the
    parcel PIN when known. Legacy pin-less rows stay entitled via the
    coordinate match in has_purchased_report; no backfill."""
    cur = await db.execute("PRAGMA table_info(report_purchases)")
    cols = {row[1] for row in await cur.fetchall()}
    if "pin" not in cols:
        await db.execute("ALTER TABLE report_purchases ADD COLUMN pin TEXT")
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_rp_user_pin ON report_purchases(user_id, pin)"
    )


async def _migrate_v10(db: aiosqlite.Connection) -> None:
    """Add events table for usage analytics."""
    await db.executescript("""\
CREATE TABLE IF NOT EXISTS events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    visitor_id TEXT,
    user_id    TEXT,
    event_name TEXT NOT NULL,
    event_data TEXT,
    page       TEXT,
    address    TEXT,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_name_ts ON events(event_name, created_at);
CREATE INDEX IF NOT EXISTS idx_events_visitor_ts ON events(visitor_id, created_at);
CREATE INDEX IF NOT EXISTS idx_events_ts ON events(created_at);
""")


async def _migrate_v9(db: aiosqlite.Connection) -> None:
    """Add report_purchases table for a la carte report sales."""
    await db.executescript("""\
CREATE TABLE IF NOT EXISTS report_purchases (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id               TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    stripe_session_id     TEXT UNIQUE,
    stripe_payment_intent TEXT,
    address               TEXT,
    lat                   REAL NOT NULL,
    lon                   REAL NOT NULL,
    amount_cents          INTEGER NOT NULL DEFAULT 2500,
    status                TEXT NOT NULL DEFAULT 'pending'
        CHECK(status IN ('pending', 'completed', 'refunded')),
    created_at            INTEGER NOT NULL,
    completed_at          INTEGER
);
CREATE INDEX IF NOT EXISTS idx_rp_user ON report_purchases(user_id);
CREATE INDEX IF NOT EXISTS idx_rp_location ON report_purchases(user_id, lat, lon);
CREATE INDEX IF NOT EXISTS idx_rp_session ON report_purchases(stripe_session_id);
""")


async def _migrate_v8(db: aiosqlite.Connection) -> None:
    """Add language column to conversations and request_logs tables."""
    for table in ("conversations", "request_logs"):
        cur = await db.execute(f"PRAGMA table_info({table})")
        cols = {row[1] for row in await cur.fetchall()}
        if "language" not in cols:
            await db.execute(
                f"ALTER TABLE {table} ADD COLUMN language TEXT DEFAULT 'en'"
            )


async def _migrate_v7(db: aiosqlite.Connection) -> None:
    """Add Stripe columns to users table."""
    cur = await db.execute("PRAGMA table_info(users)")
    cols = {row[1] for row in await cur.fetchall()}
    if "stripe_customer_id" not in cols:
        await db.execute("ALTER TABLE users ADD COLUMN stripe_customer_id TEXT")
    if "stripe_subscription_id" not in cols:
        await db.execute("ALTER TABLE users ADD COLUMN stripe_subscription_id TEXT")


async def _migrate_v6(db: aiosqlite.Connection) -> None:
    """Add conversation_shares table for shareable links."""
    await db.executescript(_SCHEMA_V6)


async def _migrate_v4(db: aiosqlite.Connection) -> None:
    """Add users and refresh_tokens tables; add user_id to request_logs and llm_calls."""
    await db.executescript(_SCHEMA_V4)
    for table in ("request_logs", "llm_calls"):
        cur = await db.execute(f"PRAGMA table_info({table})")
        cols = {row[1] for row in await cur.fetchall()}
        if "user_id" not in cols:
            await db.execute(f"ALTER TABLE {table} ADD COLUMN user_id TEXT")


async def _migrate_v5(db: aiosqlite.Connection) -> None:
    """Add user_id to conversations table for per-user scoping."""
    cur = await db.execute("PRAGMA table_info(conversations)")
    cols = {row[1] for row in await cur.fetchall()}
    if "user_id" not in cols:
        await db.execute("ALTER TABLE conversations ADD COLUMN user_id TEXT")
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_conversations_user ON conversations(user_id)"
        )


async def _migrate_v3(db: aiosqlite.Connection) -> None:
    """Add summary_json column if it doesn't already exist."""
    cur = await db.execute("PRAGMA table_info(messages)")
    cols = {row[1] for row in await cur.fetchall()}
    if "summary_json" not in cols:
        await db.execute("ALTER TABLE messages ADD COLUMN summary_json TEXT")


async def _migrate_v20(db: aiosqlite.Connection) -> None:
    """Billing (Phase 9, decision Item 123). ``subscriptions``: one row per account with its Stripe customer and the
    subscription's state as Stripe last reported it (re-read from Stripe on every webhook, so event order doesn't
    matter); Pro is derived from it at read time, and webhooks never write ``users.tier`` again (an admin who
    subscribed used to become ``premium``, then ``free``). ``stripe_events``: every processed event id once
    (replays do nothing). ``entitlement_uses``: the one free Deep analysis, under ``user:<id>`` and an HMAC of each
    sign-in identity (``idh:``), so deleting the account or moving an identity doesn't hand out a second one."""
    await db.executescript("""\
CREATE TABLE IF NOT EXISTS subscriptions (
    user_id                 TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    stripe_customer_id      TEXT NOT NULL UNIQUE,
    stripe_subscription_id  TEXT,
    status                  TEXT,
    price_interval          TEXT,
    current_period_end      INTEGER,
    cancel_at_period_end    INTEGER NOT NULL DEFAULT 0,
    checkout_session_id     TEXT,
    checkout_interval       TEXT,
    checkout_expires_at     INTEGER,
    synced_at               INTEGER NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_subscriptions_sub ON subscriptions(stripe_subscription_id)
    WHERE stripe_subscription_id IS NOT NULL;
CREATE TABLE IF NOT EXISTS stripe_events (
    event_id     TEXT PRIMARY KEY,
    type         TEXT NOT NULL,
    received_at  INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS entitlement_uses (
    subject  TEXT NOT NULL,
    kind     TEXT NOT NULL,
    pin      TEXT NOT NULL,
    used_at  INTEGER NOT NULL,
    PRIMARY KEY (subject, kind)
);
""")


async def _migrate_v21(db: aiosqlite.Connection) -> None:
    """Deep analysis (Phase 9, decision Item 124). ``deep_projects``: one row per account and lot with the project
    the builder last chose, their own numbers and the approval step they marked done. Deleted with the account (the
    free-use record in ``entitlement_uses`` survives by design; the project details don't)."""
    await db.executescript("""\
CREATE TABLE IF NOT EXISTS deep_projects (
    user_id       TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    pin           TEXT NOT NULL,
    project_json  TEXT,
    numbers_json  TEXT,
    step          INTEGER NOT NULL DEFAULT 0,
    updated_at    INTEGER NOT NULL,
    PRIMARY KEY (user_id, pin)
);
""")


async def _migrate_v22(db: aiosqlite.Connection) -> None:
    """Suggest a correction (decision Item 129). ``lot_corrections``: one row per report that a lot's estimated
    building facts are wrong. Signed in = ``user_id`` (deleted with the account); signed out = the signed ``ul_anon``
    cookie id plus an HMAC of the network address (``ip_hash``; a raw IP is never stored). ``shown`` is the server's
    snapshot of what the card showed. Nothing here is applied without a person's review (``status``)."""
    await db.executescript("""\
CREATE TABLE IF NOT EXISTS lot_corrections (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      TEXT REFERENCES users(id) ON DELETE CASCADE,
    anon_id      TEXT,
    ip_hash      TEXT,
    pin10        TEXT NOT NULL,
    kinds        TEXT NOT NULL,
    stories      INTEGER,
    area_dir     TEXT CHECK (area_dir IN ('high', 'low')),
    note         TEXT CHECK (note IS NULL OR length(note) <= 280),
    shown        TEXT,
    status       TEXT NOT NULL DEFAULT 'new'
                 CHECK (status IN ('new', 'accepted', 'rejected', 'duplicate', 'stale')),
    reviewed_by  TEXT,
    reviewed_at  INTEGER,
    review_note  TEXT,
    created_at   INTEGER NOT NULL,
    CHECK (user_id IS NOT NULL OR anon_id IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS idx_lot_corrections_status ON lot_corrections(status, created_at);
CREATE INDEX IF NOT EXISTS idx_lot_corrections_pin ON lot_corrections(pin10);
CREATE INDEX IF NOT EXISTS idx_lot_corrections_anon ON lot_corrections(anon_id);
CREATE INDEX IF NOT EXISTS idx_lot_corrections_ip ON lot_corrections(ip_hash, created_at);
""")


async def _migrate_v23(db: aiosqlite.Connection) -> None:
    """Suggest a correction, review (decision Item 129, PR 4): ``lot_corrections.applied`` holds what an accepted
    report applies, as the reviewer set it (JSON ``{"stories": n}`` or ``{"empty": true}``; ``{}`` = accepted as a
    case for the Assessor, nothing applied). Read only by the export to ``user_corrections.json``."""
    cur = await db.execute("PRAGMA table_info(lot_corrections)")
    if "applied" not in {r[1] for r in await cur.fetchall()}:
        await db.execute("ALTER TABLE lot_corrections ADD COLUMN applied TEXT")


async def _migrate_v24(db: aiosqlite.Connection) -> None:
    """The MCP connector's authorization server (decision Items 139, 141+; additive, so an older image that ignores
    the stamp keeps working). Every secret is stored as its SHA-256 hash, never in the clear. No foreign key on
    ``user_id`` (the development stand-in user has no users row); ``delete_user_account`` deletes these rows.

    - ``oauth_codes``: one row per authorization code (60 s, single use: consumed by ``DELETE ... RETURNING``).
    - ``oauth_tokens``: access (1 h) and refresh (90 days without use) tokens. A ``family`` is one connection: the
      first pair and every rotation after it. ``state`` active / rotated (a refresh token already exchanged; its
      ``successor`` names the next) / revoked.
    - ``oauth_client_cache``: fetched Client ID Metadata Documents, at most 24 h.
    - ``mcp_calls``: one row per tool call. No PIN, address or query text."""
    await db.executescript("""
CREATE TABLE IF NOT EXISTS oauth_codes (
    code_hash      TEXT PRIMARY KEY,
    user_id        TEXT NOT NULL,
    client_id      TEXT NOT NULL,
    redirect_uri   TEXT NOT NULL,
    code_challenge TEXT NOT NULL,
    scope          TEXT NOT NULL,
    resource       TEXT NOT NULL,
    expires_at     INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS oauth_tokens (
    token_hash   TEXT PRIMARY KEY,
    kind         TEXT NOT NULL CHECK (kind IN ('access', 'refresh')),
    family       TEXT NOT NULL,
    user_id      TEXT NOT NULL,
    client_id    TEXT NOT NULL,
    scope        TEXT NOT NULL,
    resource     TEXT NOT NULL,
    state        TEXT NOT NULL DEFAULT 'active' CHECK (state IN ('active', 'rotated', 'revoked')),
    successor    TEXT,
    created_at   INTEGER NOT NULL,
    expires_at   INTEGER NOT NULL,
    last_used_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_oauth_tokens_family ON oauth_tokens(family);
CREATE INDEX IF NOT EXISTS idx_oauth_tokens_user ON oauth_tokens(user_id);
CREATE TABLE IF NOT EXISTS oauth_client_cache (
    client_id   TEXT PRIMARY KEY,
    document    TEXT NOT NULL,
    fetched_at  INTEGER NOT NULL,
    expires_at  INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS mcp_calls (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     TEXT NOT NULL,
    client_id   TEXT NOT NULL,
    tool        TEXT NOT NULL,
    status      TEXT NOT NULL,
    ms          INTEGER NOT NULL,
    units       INTEGER NOT NULL DEFAULT 1,
    error_class TEXT,
    created_at  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_mcp_calls_user ON mcp_calls(user_id, created_at);
""")


async def _migrate_v25(db: aiosqlite.Connection) -> None:
    """The MCP connector verifies signed client assertions (``private_key_jwt``, decision Item 148; additive).

    - ``oauth_tokens.auth_method``: how the client authenticated when the pair was issued ('none' or
      'private_key_jwt'). A family that has used an assertion needs one on every later refresh (no downgrade).
    - ``oauth_assertion_jti``: each assertion's ``jti`` (hashed) until its ``exp``, so it is single use across a
      restart or deploy.
    - ``oauth_jwks_cache``: the client's key set from its ``jwks_uri``; ``expires_at`` from Cache-Control, and
      the row stays as the last good set for 24 h after ``fetched_at``."""
    cur = await db.execute("PRAGMA table_info(oauth_tokens)")
    if "auth_method" not in {r[1] for r in await cur.fetchall()}:
        await db.execute("ALTER TABLE oauth_tokens ADD COLUMN auth_method TEXT NOT NULL DEFAULT 'none'")
    await db.executescript("""
CREATE TABLE IF NOT EXISTS oauth_assertion_jti (
    client_id  TEXT NOT NULL,
    jti_hash   TEXT NOT NULL,
    expires_at INTEGER NOT NULL,
    PRIMARY KEY (client_id, jti_hash)
);
CREATE INDEX IF NOT EXISTS idx_oauth_assertion_jti_exp ON oauth_assertion_jti(expires_at);
CREATE TABLE IF NOT EXISTS oauth_jwks_cache (
    client_id  TEXT PRIMARY KEY,
    jwks       TEXT NOT NULL,
    fetched_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL
);
""")


async def _migrate_v26(db: aiosqlite.Connection) -> None:
    """Distinct lots opened per account per Chicago day, in SQLite instead of memory (decision Item 150; additive).
    Shared by Deep analysis and the MCP connector's full Profiles (60 a day, PRD §8), so it survives a deploy.

    - ``lot_daily_keys``: one random HMAC key per Chicago day. Rows older than 48 h are deleted with their day's
      opens, so a lot hash can't be tested against a guessed PIN once its key is gone.
    - ``lot_opens``: ``HMAC(day key, PIN10)`` per account and day. Never the PIN itself."""
    await db.executescript("""
CREATE TABLE IF NOT EXISTS lot_daily_keys (
    day        TEXT PRIMARY KEY,
    key        TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS lot_opens (
    user_id    TEXT NOT NULL,
    day        TEXT NOT NULL,
    lot_hash   TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    PRIMARY KEY (user_id, day, lot_hash)
);
CREATE INDEX IF NOT EXISTS idx_lot_opens_created ON lot_opens(created_at);
""")


async def init_db() -> None:
    """Open the database and create tables if needed."""
    global _db
    settings = get_settings()
    db_path = Path(settings.db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    _db = await aiosqlite.connect(str(db_path))
    _db.row_factory = aiosqlite.Row
    await _db.execute("PRAGMA journal_mode=WAL")
    await _db.execute("PRAGMA foreign_keys=ON")

    await _db.executescript(_SCHEMA)

    cur = await _db.execute("SELECT version FROM schema_version")
    row = await cur.fetchone()
    if row is None:
        await _db.execute("INSERT INTO schema_version VALUES (?)", (_SCHEMA_VERSION,))
        await _db.executescript(_SCHEMA_V2)
        await _migrate_v3(_db)
        await _migrate_v4(_db)
        await _migrate_v5(_db)
        await _migrate_v6(_db)
        await _migrate_v7(_db)
        await _migrate_v8(_db)
        await _migrate_v9(_db)
        await _migrate_v10(_db)
        await _migrate_v11(_db)
        await _migrate_v12(_db)
        await _migrate_v13(_db)
        await _migrate_v14(_db)
        await _migrate_v15(_db)
        await _migrate_v16(_db)
        await _migrate_v17(_db)
        await _migrate_v18(_db)
        await _migrate_v19(_db)
        await _migrate_v20(_db)
        await _migrate_v21(_db)
        await _migrate_v22(_db)
        await _migrate_v23(_db)
        await _migrate_v24(_db)
        await _migrate_v25(_db)
        await _migrate_v26(_db)
        await _db.commit()
    else:
        version = row[0]
        start_version = version
        if version < 2:
            await _db.executescript(_SCHEMA_V2)
            version = 2
        if version < 3:
            await _migrate_v3(_db)
            version = 3
        if version < 4:
            await _migrate_v4(_db)
            version = 4
        if version < 5:
            await _migrate_v5(_db)
            version = 5
        if version < 6:
            await _migrate_v6(_db)
            version = 6
        if version < 7:
            await _migrate_v7(_db)
            version = 7
        if version < 8:
            await _migrate_v8(_db)
            version = 8
        if version < 9:
            await _migrate_v9(_db)
            version = 9
        if version < 10:
            await _migrate_v10(_db)
            version = 10
        if version < 11:
            await _migrate_v11(_db)
            version = 11
        if version < 12:
            await _migrate_v12(_db)
            version = 12
        if version < 13:
            await _migrate_v13(_db)
            version = 13
        if version < 14:
            await _migrate_v14(_db)
            version = 14
        if version < 15:
            await _migrate_v15(_db)
            version = 15
        if version < 16:
            await _migrate_v16(_db)
            version = 16
        if version < 17:
            await _migrate_v17(_db)
            version = 17
        if version < 18:
            await _migrate_v18(_db)
            version = 18
        if version < 19:
            await _migrate_v19(_db)
            version = 19
        if version < 20:
            await _migrate_v20(_db)
            version = 20
        if version < 21:
            await _migrate_v21(_db)
            version = 21
        if version < 22:
            await _migrate_v22(_db)
            version = 22
        if version < 23:
            await _migrate_v23(_db)
            version = 23
        if version < 24:
            await _migrate_v24(_db)
            version = 24
        if version < 25:
            await _migrate_v25(_db)
            version = 25
        if version < 26:
            await _migrate_v26(_db)
            version = 26
        # Compare against the STARTING version: after the chain runs, the local
        # `version` always equals _SCHEMA_VERSION, so the old `version !=
        # _SCHEMA_VERSION` check never fired and the stamp was never persisted —
        # every boot re-ran the (idempotent) migrations from the stale stamp.
        if start_version != version:
            await _db.execute(
                "UPDATE schema_version SET version = ?", (version,)
            )
            await _db.commit()
            log.info(
                "Migrated database schema from v%d to v%d", start_version, version
            )


async def close_db() -> None:
    global _db
    if _db:
        await _db.close()
        _db = None


def _get_db() -> aiosqlite.Connection:
    if _db is None:
        raise RuntimeError("Database not initialized — call init_db() first")
    return _db


def _now_ms() -> int:
    return int(time.time() * 1000)


# ---------------------------------------------------------------------------
# Conversations
# ---------------------------------------------------------------------------

async def list_conversations(user_id: str | None = None) -> list[dict]:
    db = _get_db()
    if user_id:
        cur = await db.execute(
            """
            SELECT c.id, c.title, c.language, c.created_at, c.updated_at,
                   COUNT(CASE WHEN m.role = 'user' THEN 1 END) as message_count
            FROM conversations c
            LEFT JOIN messages m ON m.conversation_id = c.id
            WHERE c.user_id = ? OR c.user_id IS NULL
            GROUP BY c.id
            ORDER BY c.updated_at DESC
            """,
            (user_id,),
        )
    else:
        cur = await db.execute(
            """
            SELECT c.id, c.title, c.language, c.created_at, c.updated_at,
                   COUNT(CASE WHEN m.role = 'user' THEN 1 END) as message_count
            FROM conversations c
            LEFT JOIN messages m ON m.conversation_id = c.id
            GROUP BY c.id
            ORDER BY c.updated_at DESC
            """
        )
    rows = await cur.fetchall()
    return [
        {
            "id": r["id"],
            "title": r["title"],
            "language": r["language"] or "en",
            "created_at": r["created_at"],
            "updated_at": r["updated_at"],
            "message_count": r["message_count"],
        }
        for r in rows
    ]


async def get_conversation(
    conv_id: str, user_id: str | None = None,
) -> dict | None:
    db = _get_db()
    if user_id:
        cur = await db.execute(
            "SELECT id, title, language, created_at, updated_at FROM conversations "
            "WHERE id = ? AND (user_id = ? OR user_id IS NULL)",
            (conv_id, user_id),
        )
    else:
        cur = await db.execute(
            "SELECT id, title, language, created_at, updated_at FROM conversations WHERE id = ?",
            (conv_id,),
        )
    conv = await cur.fetchone()
    if conv is None:
        return None

    cur = await db.execute(
        "SELECT role, content, context_json, plan_json, map_data_json, map_fetched_at, summary_json, created_at "
        "FROM messages WHERE conversation_id = ? ORDER BY position",
        (conv_id,),
    )
    rows = await cur.fetchall()
    messages = []
    for r in rows:
        msg: dict[str, Any] = {"role": r["role"], "content": r["content"], "created_at": r["created_at"]}
        if r["context_json"]:
            msg["context"] = json.loads(r["context_json"])
        if r["plan_json"]:
            msg["plan"] = json.loads(r["plan_json"])
        if r["map_data_json"]:
            msg["map_data"] = json.loads(r["map_data_json"])
        if r["map_fetched_at"]:
            msg["map_fetched_at"] = r["map_fetched_at"]
        if r["summary_json"]:
            msg["summary"] = json.loads(r["summary_json"])
        messages.append(msg)

    return {
        "id": conv["id"],
        "title": conv["title"],
        "language": conv["language"] or "en",
        "messages": messages,
        "created_at": conv["created_at"],
        "updated_at": conv["updated_at"],
    }


async def create_conversation(
    conv_id: str, title: str, user_id: str | None = None,
    language: str = "en",
) -> dict:
    db = _get_db()
    now = _now_ms()
    await db.execute(
        "INSERT INTO conversations (id, title, user_id, language, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
        (conv_id, title, user_id, language, now, now),
    )
    await db.commit()
    return {"id": conv_id, "title": title, "language": language, "created_at": now, "updated_at": now}


def _facts_json(msg: dict, now_ms: int) -> str | None:
    """The fact snapshot for an assistant message that resolved a parcel (data_health/facts.py), built here from
    the validated context. Never read from the client's payload: the message dict has no ``facts`` key by
    construction (``StoredMessage`` drops unknown fields). None for a user turn, an answer about the area or the
    code, or a context we cannot read: a missing snapshot must never fail the save."""
    if msg.get("role") != "assistant" or not msg.get("context"):
        return None
    try:
        from datetime import datetime, timezone

        from backend.data_health import facts
        from backend.models import ContextObject

        ctx = ContextObject.model_validate(msg["context"])
        answered = datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        loc = (msg.get("plan") or {}).get("location") or {}
        snap = facts.snapshot(ctx, answered_at=answered, lat=loc.get("resolved_lat"), lon=loc.get("resolved_lon"))
        return json.dumps(snap, separators=(",", ":")) if facts.resolved_parcel(snap) else None
    except Exception:
        log.warning("Could not build a fact snapshot for a stored message", exc_info=True)
        return None


async def save_messages(conv_id: str, messages: list[dict]) -> None:
    db = _get_db()

    cur = await db.execute(
        "SELECT COALESCE(MAX(position), -1) FROM messages WHERE conversation_id = ?",
        (conv_id,),
    )
    row = await cur.fetchone()
    next_pos = row[0] + 1

    now = _now_ms()
    for i, msg in enumerate(messages):
        await db.execute(
            """
            INSERT INTO messages
              (conversation_id, role, content, context_json, plan_json,
               map_data_json, map_fetched_at, summary_json, position, created_at, facts_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                conv_id,
                msg["role"],
                msg["content"],
                json.dumps(msg["context"]) if msg.get("context") else None,
                json.dumps(msg["plan"]) if msg.get("plan") else None,
                json.dumps(msg["map_data"]) if msg.get("map_data") else None,
                msg.get("map_fetched_at"),
                json.dumps(msg["summary"]) if msg.get("summary") else None,
                next_pos + i,
                now,
                _facts_json(msg, now),
            ),
        )

    await db.execute(
        "UPDATE conversations SET updated_at = ?, title = COALESCE(?, title) WHERE id = ?",
        (now, _title_from_messages(conv_id, messages), conv_id),
    )
    await db.commit()


def _title_from_messages(conv_id: str, messages: list[dict]) -> str | None:
    """Generate a title from the first user message if this is the first save."""
    for msg in messages:
        if msg["role"] == "user":
            content = msg["content"].strip()
            return content[:47] + "..." if len(content) > 50 else content
    return None


async def update_message_map_data(
    conv_id: str, position: int, map_data: dict, fetched_at: int | None = None,
) -> None:
    db = _get_db()
    await db.execute(
        """
        UPDATE messages
        SET map_data_json = ?, map_fetched_at = ?
        WHERE conversation_id = ? AND position = ?
        """,
        (json.dumps(map_data), fetched_at or _now_ms(), conv_id, position),
    )
    await db.commit()


async def delete_conversation(
    conv_id: str, user_id: str | None = None,
) -> bool:
    conn = _get_db()
    # CASCADE handles DB rows; clean up files on disk
    try:
        import shutil
        settings = get_settings()
        upload_dir = settings.upload_dir / conv_id
        if upload_dir.is_dir():
            shutil.rmtree(upload_dir)
    except Exception:
        pass
    if user_id:
        cur = await conn.execute(
            "DELETE FROM conversations WHERE id = ? AND (user_id = ? OR user_id IS NULL)",
            (conv_id, user_id),
        )
    else:
        cur = await conn.execute("DELETE FROM conversations WHERE id = ?", (conv_id,))
    await conn.commit()
    return cur.rowcount > 0


async def clear_all_conversations(user_id: str | None = None) -> None:
    conn = _get_db()
    owner_filter = "user_id = ? OR user_id IS NULL" if user_id else "1 = 1"
    params = (user_id,) if user_id else ()
    # Remove only this user's upload files. (This used to rmtree the whole
    # upload dir, so one user's "clear all" deleted every user's files.)
    cur = await conn.execute(
        "SELECT storage_path FROM uploads WHERE conversation_id IN "
        f"(SELECT id FROM conversations WHERE {owner_filter})",
        params,
    )
    for row in await cur.fetchall():
        try:
            Path(row["storage_path"]).unlink(missing_ok=True)
        except OSError:
            log.warning("could not remove upload file %s", row["storage_path"])
    await conn.execute(f"DELETE FROM conversations WHERE {owner_filter}", params)
    await conn.commit()


async def get_turn_summaries(conv_id: str) -> list[dict]:
    """Load all TurnSummary objects for a conversation."""
    db = _get_db()
    cur = await db.execute(
        "SELECT summary_json FROM messages WHERE conversation_id = ? AND summary_json IS NOT NULL ORDER BY position",
        (conv_id,),
    )
    rows = await cur.fetchall()
    return [json.loads(r["summary_json"]) for r in rows]


async def count_user_messages(conv_id: str) -> int:
    db = _get_db()
    cur = await db.execute(
        "SELECT COUNT(*) FROM messages WHERE conversation_id = ? AND role = 'user'",
        (conv_id,),
    )
    row = await cur.fetchone()
    return row[0]


# ---------------------------------------------------------------------------
# Conversation sharing
# ---------------------------------------------------------------------------


async def create_share_token(
    conv_id: str, user_id: str,
) -> dict:
    db = _get_db()
    cur = await db.execute(
        "SELECT id FROM conversations WHERE id = ? AND (user_id = ? OR user_id IS NULL)",
        (conv_id, user_id),
    )
    if not await cur.fetchone():
        return {}
    await db.execute(
        "DELETE FROM conversation_shares WHERE conversation_id = ?",
        (conv_id,),
    )
    token = secrets.token_urlsafe(22)
    now = _now_ms()
    await db.execute(
        "INSERT INTO conversation_shares (conversation_id, token, created_by, created_at) VALUES (?, ?, ?, ?)",
        (conv_id, token, user_id, now),
    )
    await db.commit()
    return {"token": token, "conversation_id": conv_id, "created_at": now}


async def get_share(token: str) -> dict | None:
    db = _get_db()
    cur = await db.execute(
        "SELECT conversation_id, token, created_by, created_at FROM conversation_shares WHERE token = ?",
        (token,),
    )
    row = await cur.fetchone()
    return dict(row) if row else None


async def get_conversation_share(conv_id: str) -> dict | None:
    db = _get_db()
    cur = await db.execute(
        "SELECT token, created_by, created_at FROM conversation_shares WHERE conversation_id = ?",
        (conv_id,),
    )
    row = await cur.fetchone()
    return dict(row) if row else None


async def user_owns_conversation(conv_id: str, user_id: str) -> bool:
    """Same ownership rule as get_conversation's user-scoped branch."""
    db = _get_db()
    cur = await db.execute(
        "SELECT 1 FROM conversations WHERE id = ? AND (user_id = ? OR user_id IS NULL)",
        (conv_id, user_id),
    )
    return await cur.fetchone() is not None


async def revoke_share(conv_id: str, user_id: str) -> bool:
    db = _get_db()
    cur = await db.execute(
        """
        DELETE FROM conversation_shares
        WHERE conversation_id = ?
          AND conversation_id IN (SELECT id FROM conversations WHERE user_id = ? OR user_id IS NULL)
        """,
        (conv_id, user_id),
    )
    await db.commit()
    return cur.rowcount > 0


async def get_shared_conversation(token: str) -> dict | None:
    share = await get_share(token)
    if not share:
        return None
    return await get_conversation(share["conversation_id"])


# ---------------------------------------------------------------------------
# Uploads
# ---------------------------------------------------------------------------

async def save_upload(
    upload_id: str,
    conversation_id: str,
    filename: str,
    mime_type: str | None,
    size_bytes: int,
    storage_path: str,
) -> dict:
    db = _get_db()
    now = _now_ms()
    await db.execute(
        """
        INSERT INTO uploads (id, conversation_id, filename, mime_type, size_bytes, storage_path, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (upload_id, conversation_id, filename, mime_type, size_bytes, storage_path, now),
    )
    await db.commit()
    return {
        "id": upload_id,
        "conversation_id": conversation_id,
        "filename": filename,
        "mime_type": mime_type,
        "size_bytes": size_bytes,
        "created_at": now,
    }


async def get_upload(upload_id: str) -> dict | None:
    db = _get_db()
    cur = await db.execute(
        "SELECT id, conversation_id, filename, mime_type, size_bytes, storage_path, created_at "
        "FROM uploads WHERE id = ?",
        (upload_id,),
    )
    row = await cur.fetchone()
    if row is None:
        return None
    return dict(row)


async def get_uploads_for_conversation(conv_id: str) -> list[dict]:
    db = _get_db()
    cur = await db.execute(
        "SELECT id, conversation_id, filename, mime_type, size_bytes, created_at "
        "FROM uploads WHERE conversation_id = ? ORDER BY created_at",
        (conv_id,),
    )
    rows = await cur.fetchall()
    return [dict(r) for r in rows]


async def delete_upload(upload_id: str) -> bool:
    db = _get_db()
    cur = await db.execute("DELETE FROM uploads WHERE id = ?", (upload_id,))
    await db.commit()
    return cur.rowcount > 0


# ---------------------------------------------------------------------------
# Bulk import (localStorage migration)
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# LLM call logging
# ---------------------------------------------------------------------------

async def save_llm_call(
    *,
    request_group: str,
    conversation_id: str | None,
    phase: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    cache_read_tokens: int = 0,
    cache_create_tokens: int = 0,
    duration_ms: int,
    status: str = "ok",
    error_message: str | None = None,
    user_id: str | None = None,
) -> None:
    db = _get_db()
    await db.execute(
        """
        INSERT INTO llm_calls
          (request_group, conversation_id, phase, model, input_tokens, output_tokens,
           cache_read_tokens, cache_create_tokens, duration_ms, status, error_message, created_at, user_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            request_group, conversation_id, phase, model,
            input_tokens, output_tokens, cache_read_tokens, cache_create_tokens,
            duration_ms, status, error_message, _now_ms(), user_id,
        ),
    )
    await db.commit()


async def save_request_log(
    *,
    request_group: str,
    conversation_id: str | None,
    user_message: str,
    intent: str | None = None,
    community_area: int | None = None,
    community_area_name: str | None = None,
    sources: list[str] | None = None,
    total_duration_ms: int,
    status: str = "ok",
    error_message: str | None = None,
    language: str = "en",
) -> None:
    db = _get_db()
    await db.execute(
        """
        INSERT OR IGNORE INTO request_logs
          (request_group, conversation_id, user_message, intent, community_area,
           community_area_name, sources, total_duration_ms, status, error_message,
           language, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            request_group, conversation_id, user_message, intent,
            community_area, community_area_name,
            json.dumps(sources) if sources else None,
            total_duration_ms, status, error_message, language, _now_ms(),
        ),
    )
    await db.commit()


# ---------------------------------------------------------------------------
# Admin queries
# ---------------------------------------------------------------------------

def _period_cutoff_ms(period: str) -> int | None:
    """Convert a period string to a millisecond cutoff timestamp."""
    if period == "all":
        return None
    import datetime
    now = time.time() * 1000
    if period == "today":
        midnight = datetime.datetime.now().replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        return int(midnight.timestamp() * 1000)
    days_map = {"7d": 7, "30d": 30, "90d": 90}
    days = days_map.get(period, 30)
    return int(now - days * 86_400_000)


async def get_admin_overview(period: str) -> dict:
    db = _get_db()
    cutoff = _period_cutoff_ms(period)
    where = "WHERE created_at >= ?" if cutoff else ""
    params: tuple = (cutoff,) if cutoff else ()

    cur = await db.execute(
        f"""
        SELECT
            COUNT(*) as count,
            COALESCE(SUM(input_tokens), 0) as input_tokens,
            COALESCE(SUM(output_tokens), 0) as output_tokens,
            COALESCE(SUM(cache_read_tokens), 0) as cache_read_tokens,
            COALESCE(SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END), 0) as error_count
        FROM llm_calls {where}
        """,
        params,
    )
    row = await cur.fetchone()

    cur2 = await db.execute(
        f"""
        SELECT model,
            COUNT(*) as count,
            COALESCE(SUM(input_tokens), 0) as input_tokens,
            COALESCE(SUM(output_tokens), 0) as output_tokens
        FROM llm_calls {where}
        GROUP BY model
        """,
        params,
    )
    by_model = {
        r["model"]: {
            "count": r["count"],
            "input_tokens": r["input_tokens"],
            "output_tokens": r["output_tokens"],
        }
        for r in await cur2.fetchall()
    }

    cur3 = await db.execute(
        f"""
        SELECT phase,
            COUNT(*) as count,
            COALESCE(SUM(input_tokens), 0) as input_tokens,
            COALESCE(SUM(output_tokens), 0) as output_tokens,
            COALESCE(AVG(duration_ms), 0) as avg_duration_ms
        FROM llm_calls {where}
        GROUP BY phase
        """,
        params,
    )
    by_phase = {
        r["phase"]: {
            "count": r["count"],
            "input_tokens": r["input_tokens"],
            "output_tokens": r["output_tokens"],
            "avg_duration_ms": round(r["avg_duration_ms"]),
        }
        for r in await cur3.fetchall()
    }

    # Count distinct request groups for "total requests"
    cur4 = await db.execute(
        f"SELECT COUNT(DISTINCT request_group) as cnt FROM llm_calls {where}",
        params,
    )
    total_requests = (await cur4.fetchone())["cnt"]

    return {
        "total_requests": total_requests,
        "total_llm_calls": row["count"],
        "total_input_tokens": row["input_tokens"],
        "total_output_tokens": row["output_tokens"],
        "total_cache_read_tokens": row["cache_read_tokens"],
        "error_count": row["error_count"],
        "by_model": by_model,
        "by_phase": by_phase,
    }


async def get_admin_timeseries(period: str, bucket: str = "day") -> list[dict]:
    db = _get_db()
    cutoff = _period_cutoff_ms(period)
    where = "WHERE created_at >= ?" if cutoff else ""
    params: tuple = (cutoff,) if cutoff else ()

    if bucket == "hour":
        bucket_expr = "strftime('%Y-%m-%dT%H:00', created_at / 1000, 'unixepoch')"
    else:
        bucket_expr = "strftime('%Y-%m-%d', created_at / 1000, 'unixepoch')"

    cur = await db.execute(
        f"""
        SELECT {bucket_expr} as bucket,
            COUNT(DISTINCT request_group) as request_count,
            COALESCE(SUM(input_tokens), 0) as input_tokens,
            COALESCE(SUM(output_tokens), 0) as output_tokens,
            COALESCE(AVG(duration_ms), 0) as avg_duration_ms,
            COALESCE(SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END), 0) as error_count
        FROM llm_calls {where}
        GROUP BY bucket
        ORDER BY bucket
        """,
        params,
    )
    return [dict(r) for r in await cur.fetchall()]


async def get_admin_latency(period: str) -> list[dict]:
    db = _get_db()
    cutoff = _period_cutoff_ms(period)
    where = "WHERE status = 'ok'" + (" AND created_at >= ?" if cutoff else "")
    params: tuple = (cutoff,) if cutoff else ()

    phases = ["conversation", "router", "synthesizer"]
    results = []
    for phase in phases:
        phase_where = where + " AND phase = ?"
        phase_params = params + (phase,)
        cur = await db.execute(
            f"""
            SELECT duration_ms FROM llm_calls {phase_where}
            ORDER BY duration_ms
            """,
            phase_params,
        )
        rows = [r["duration_ms"] for r in await cur.fetchall()]
        if not rows:
            continue
        n = len(rows)
        results.append({
            "phase": phase,
            "p50_ms": rows[n // 2],
            "p90_ms": rows[int(n * 0.9)],
            "p99_ms": rows[min(int(n * 0.99), n - 1)],
            "count": n,
        })

    return results


async def get_admin_conversation_stats() -> dict:
    db = _get_db()
    cur = await db.execute("SELECT COUNT(*) as cnt FROM conversations")
    total_convs = (await cur.fetchone())["cnt"]

    cur = await db.execute("SELECT COUNT(*) as cnt FROM messages")
    total_msgs = (await cur.fetchone())["cnt"]

    import datetime
    midnight = datetime.datetime.now().replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    midnight_ms = int(midnight.timestamp() * 1000)
    cur = await db.execute(
        "SELECT COUNT(*) as cnt FROM conversations WHERE created_at >= ?",
        (midnight_ms,),
    )
    today_convs = (await cur.fetchone())["cnt"]

    return {
        "total_conversations": total_convs,
        "total_messages": total_msgs,
        "avg_messages_per_conversation": round(total_msgs / total_convs, 1) if total_convs else 0,
        "conversations_today": today_convs,
    }


async def get_admin_request_logs(limit: int = 50, offset: int = 0) -> list[dict]:
    db = _get_db()
    cur = await db.execute(
        """
        SELECT id, request_group, conversation_id, user_message, intent,
               community_area_name, sources, total_duration_ms, status,
               error_message, created_at
        FROM request_logs
        ORDER BY created_at DESC
        LIMIT ? OFFSET ?
        """,
        (limit, offset),
    )
    rows = await cur.fetchall()
    results = []
    for r in rows:
        entry = dict(r)
        entry["sources"] = json.loads(entry["sources"]) if entry["sources"] else []
        results.append(entry)
    return results


# ---------------------------------------------------------------------------
# Users & auth
# ---------------------------------------------------------------------------

async def upsert_user(
    user_id: str,
    email: str,
    name: str,
    picture_url: str | None,
    google_id: str,
) -> dict:
    db = _get_db()
    now = _now_ms()
    await db.execute(
        """
        INSERT INTO users (id, email, name, picture_url, google_id, tier, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, 'free', ?, ?)
        ON CONFLICT(google_id) DO UPDATE SET
            email = excluded.email,
            name = excluded.name,
            picture_url = excluded.picture_url,
            updated_at = ?
        """,
        (user_id, email, name, picture_url, google_id, now, now, now),
    )
    cur = await db.execute("SELECT * FROM users WHERE google_id = ?", (google_id,))
    row = dict(await cur.fetchone())
    await db.execute(
        "INSERT OR IGNORE INTO identities (provider, subject, user_id, email, created_at, last_used_at) "
        "VALUES ('google', ?, ?, ?, ?, ?)",
        (google_id, row["id"], email, now, now),
    )
    await db.commit()
    return row


# ---------------------------------------------------------------------------
# Identities (Phase 9, decision Item 121): an account is reached only through (provider, subject)
# ---------------------------------------------------------------------------

async def get_identity(provider: str, subject: str) -> dict | None:
    cur = await _get_db().execute(
        "SELECT * FROM identities WHERE provider = ? AND subject = ?", (provider, subject),
    )
    row = await cur.fetchone()
    return dict(row) if row else None


async def list_identities(user_id: str) -> list[dict]:
    cur = await _get_db().execute(
        "SELECT * FROM identities WHERE user_id = ? ORDER BY created_at", (user_id,),
    )
    return [dict(r) for r in await cur.fetchall()]


async def _touch_identity(conn: aiosqlite.Connection, claims: dict, now: int) -> None:
    await conn.execute(
        "UPDATE identities SET email = COALESCE(?, email), email_verified = ?, private_email = ?, "
        "tenant = COALESCE(?, tenant), last_used_at = ? WHERE provider = ? AND subject = ?",
        (claims.get("email"), int(bool(claims.get("email_verified"))), int(bool(claims.get("private_email"))),
         claims.get("tenant"), now, claims["provider"], claims["subject"]),
    )


async def sign_in_identity(claims: dict, new_user_id: str) -> tuple[dict, bool]:
    """The account behind a provider identity, made on its first sign-in. Returns ``(user, created)``.

    ``claims``: provider, subject, and optionally email, email_verified, private_email, tenant, name, picture_url.
    Never looks anything up by email. Two first sign-ins at once for the same identity end on one account: the
    loser's new user row is removed (nothing can reference it yet) and the winner's is returned. No explicit
    transaction: the app shares one connection, and each statement here is atomic on its own."""
    conn = _get_db()
    now = _now_ms()
    existing = await get_identity(claims["provider"], claims["subject"])
    created = False
    if existing is None:
        await conn.execute(
            "INSERT INTO users (id, email, name, picture_url, tier, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'free', ?, ?)",
            (new_user_id, claims.get("email"), claims.get("name") or "", claims.get("picture_url"), now, now),
        )
        cur = await conn.execute(
            "INSERT OR IGNORE INTO identities (provider, subject, user_id, tenant, email, email_verified, "
            "private_email, created_at, last_used_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (claims["provider"], claims["subject"], new_user_id, claims.get("tenant"), claims.get("email"),
             int(bool(claims.get("email_verified"))), int(bool(claims.get("private_email"))), now, now),
        )
        if cur.rowcount == 1:
            created = True
        else:
            await conn.execute("DELETE FROM users WHERE id = ?", (new_user_id,))
        existing = await get_identity(claims["provider"], claims["subject"])
    if not created:
        await _touch_identity(conn, claims, now)
        # Keep the account's display fields fresh from the method used, but never blank them.
        await conn.execute(
            "UPDATE users SET email = COALESCE(?, email), name = CASE WHEN ? != '' THEN ? ELSE name END, "
            "picture_url = COALESCE(?, picture_url), updated_at = ? WHERE id = ?",
            (claims.get("email"), claims.get("name") or "", claims.get("name") or "", claims.get("picture_url"),
             now, existing["user_id"]),
        )
    await conn.commit()
    user = await get_user_by_id(existing["user_id"])
    return user, created


async def link_identity(user_id: str, claims: dict) -> str:
    """Add an identity to a signed-in account. Returns ``linked``, ``already_yours``, ``taken`` (it signs in to
    another account; nothing is merged) or ``provider_exists`` (this account already has one from that provider)."""
    conn = _get_db()
    now = _now_ms()
    cur = await conn.execute(
        "INSERT OR IGNORE INTO identities (provider, subject, user_id, tenant, email, email_verified, private_email, "
        "created_at, last_used_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (claims["provider"], claims["subject"], user_id, claims.get("tenant"), claims.get("email"),
         int(bool(claims.get("email_verified"))), int(bool(claims.get("private_email"))), now, now),
    )
    await conn.commit()
    if cur.rowcount == 1:
        return "linked"
    owner = await get_identity(claims["provider"], claims["subject"])
    if owner is not None:
        if owner["user_id"] == user_id:
            await _touch_identity(conn, claims, now)
            await conn.commit()
            return "already_yours"
        return "taken"
    return "provider_exists"


async def remove_identity(user_id: str, provider: str) -> str:
    """``removed``, ``last`` (refused: an account keeps at least one way in) or ``missing``. One statement, so two
    removals at once can't both pass the count and leave the account with none."""
    conn = _get_db()
    cur = await conn.execute(
        "DELETE FROM identities WHERE user_id = ? AND provider = ? "
        "AND (SELECT COUNT(*) FROM identities WHERE user_id = ?) > 1",
        (user_id, provider, user_id),
    )
    await conn.commit()
    if cur.rowcount == 1:
        return "removed"
    cur = await conn.execute(
        "SELECT 1 FROM identities WHERE user_id = ? AND provider = ?", (user_id, provider),
    )
    return "last" if await cur.fetchone() else "missing"


async def verified_email_elsewhere(user_id: str, email: str | None) -> str | None:
    """The provider of another account's identity that verified this same email, for the "you may already have
    an account" hint (rule 5). Only provider-verified, non-relay addresses on both sides; Microsoft never counts."""
    if not email:
        return None
    cur = await _get_db().execute(
        "SELECT provider FROM identities WHERE lower(email) = lower(?) AND email_verified = 1 "
        "AND private_email = 0 AND provider != 'microsoft' AND user_id != ? ORDER BY created_at LIMIT 1",
        (email, user_id),
    )
    row = await cur.fetchone()
    return row[0] if row else None


async def users_by_email(email: str) -> list[dict]:
    """Every account whose own email or one of whose identities' emails matches (case-insensitive)."""
    cur = await _get_db().execute(
        "SELECT * FROM users WHERE id IN (SELECT id FROM users WHERE lower(email) = lower(?) "
        "UNION SELECT user_id FROM identities WHERE lower(email) = lower(?))",
        (email, email),
    )
    return [dict(r) for r in await cur.fetchall()]


async def get_user_by_id(user_id: str) -> dict | None:
    db = _get_db()
    cur = await db.execute("SELECT * FROM users WHERE id = ?", (user_id,))
    row = await cur.fetchone()
    return dict(row) if row else None


async def get_user_by_google_id(google_id: str) -> dict | None:
    db = _get_db()
    cur = await db.execute("SELECT * FROM users WHERE google_id = ?", (google_id,))
    row = await cur.fetchone()
    return dict(row) if row else None


async def get_user_by_stripe_customer(customer_id: str) -> dict | None:
    db = _get_db()
    cur = await db.execute(
        "SELECT * FROM users WHERE stripe_customer_id = ?", (customer_id,)
    )
    row = await cur.fetchone()
    return dict(row) if row else None


async def get_user_by_email(email: str) -> dict | None:
    db = _get_db()
    cur = await db.execute(
        "SELECT * FROM users WHERE lower(email) = lower(?)", (email,)
    )
    row = await cur.fetchone()
    return dict(row) if row else None


# ---------------------------------------------------------------------------
# Subscriptions (Billing, Item 123): Stripe's state per account; Pro is derived from it in auth.
# ---------------------------------------------------------------------------

async def get_subscription(user_id: str) -> dict | None:
    cur = await _get_db().execute("SELECT * FROM subscriptions WHERE user_id = ?", (user_id,))
    row = await cur.fetchone()
    return dict(row) if row else None


async def get_subscription_by_customer(customer_id: str) -> dict | None:
    cur = await _get_db().execute("SELECT * FROM subscriptions WHERE stripe_customer_id = ?", (customer_id,))
    row = await cur.fetchone()
    return dict(row) if row else None


async def set_subscription_customer(user_id: str, customer_id: str) -> dict:
    """Record the account's Stripe customer once; a second call keeps the first (returns the stored row)."""
    conn = _get_db()
    await conn.execute(
        "INSERT INTO subscriptions (user_id, stripe_customer_id, synced_at) VALUES (?, ?, ?) "
        "ON CONFLICT(user_id) DO NOTHING",
        (user_id, customer_id, _now_ms()),
    )
    await conn.commit()
    return await get_subscription(user_id)  # type: ignore[return-value]


async def set_checkout_session(user_id: str, session_id: str, interval: str, expires_at: int) -> None:
    conn = _get_db()
    await conn.execute(
        "UPDATE subscriptions SET checkout_session_id = ?, checkout_interval = ?, checkout_expires_at = ? "
        "WHERE user_id = ?",
        (session_id, interval, expires_at, user_id),
    )
    await conn.commit()


async def write_subscription_state(
    customer_id: str, *, subscription_id: str | None, status: str | None, interval: str | None,
    current_period_end: int | None, cancel_at_period_end: bool,
) -> bool:
    """Store the subscription as Stripe reports it now. False when the customer isn't one of ours."""
    conn = _get_db()
    cur = await conn.execute(
        "UPDATE subscriptions SET stripe_subscription_id = ?, status = ?, price_interval = ?, current_period_end = ?, "
        "cancel_at_period_end = ?, checkout_session_id = NULL, checkout_interval = NULL, checkout_expires_at = NULL, "
        "synced_at = ? WHERE stripe_customer_id = ?",
        (subscription_id, status, interval, current_period_end, int(bool(cancel_at_period_end)), _now_ms(),
         customer_id),
    )
    await conn.commit()
    return cur.rowcount == 1


async def record_stripe_event(event_id: str, event_type: str) -> bool:
    """True the first time an event id is seen (process it), False for a replay."""
    conn = _get_db()
    cur = await conn.execute(
        "INSERT OR IGNORE INTO stripe_events (event_id, type, received_at) VALUES (?, ?, ?)",
        (event_id, event_type, _now_ms()),
    )
    await conn.commit()
    return cur.rowcount == 1


async def forget_stripe_event(event_id: str) -> None:
    """Processing failed: let Stripe's retry run it again."""
    conn = _get_db()
    await conn.execute("DELETE FROM stripe_events WHERE event_id = ?", (event_id,))
    await conn.commit()


async def update_user_tier(user_id: str, tier: str) -> None:
    db = _get_db()
    await db.execute(
        "UPDATE users SET tier = ?, updated_at = ? WHERE id = ?",
        (tier, _now_ms(), user_id),
    )
    await db.commit()


async def update_user_stripe(
    user_id: str, customer_id: str, subscription_id: str | None
) -> None:
    db = _get_db()
    await db.execute(
        "UPDATE users SET stripe_customer_id = ?, stripe_subscription_id = ?, updated_at = ? WHERE id = ?",
        (customer_id, subscription_id, _now_ms(), user_id),
    )
    await db.commit()


# ---------------------------------------------------------------------------
# Vouchers — time-boxed complimentary premium for early adopters
# ---------------------------------------------------------------------------

class VoucherError(Exception):
    """Redemption failure with a machine-readable reason:
    'not_found' | 'already_redeemed' | 'exhausted'."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


async def set_premium_until(user_id: str, until_ms: int | None) -> None:
    db = _get_db()
    await db.execute(
        "UPDATE users SET premium_until = ?, updated_at = ? WHERE id = ?",
        (until_ms, _now_ms(), user_id),
    )
    await db.commit()


async def create_voucher(
    code: str,
    label: str | None,
    duration_days: int,
    max_redemptions: int = 1,
) -> dict:
    db = _get_db()
    await db.execute(
        """
        INSERT INTO vouchers (code, label, duration_days, max_redemptions, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (code, label, duration_days, max_redemptions, _now_ms()),
    )
    await db.commit()
    return (await get_voucher(code)) or {}


async def get_voucher(code: str) -> dict | None:
    db = _get_db()
    cur = await db.execute("SELECT * FROM vouchers WHERE code = ?", (code,))
    row = await cur.fetchone()
    return dict(row) if row else None


async def list_vouchers() -> list[dict]:
    """All vouchers, newest first, each with its redemption history."""
    db = _get_db()
    cur = await db.execute("SELECT * FROM vouchers ORDER BY created_at DESC")
    vouchers = [dict(row) for row in await cur.fetchall()]
    for v in vouchers:
        cur = await db.execute(
            """
            SELECT vr.user_id, vr.redeemed_at, u.email, u.name
            FROM voucher_redemptions vr
            LEFT JOIN users u ON u.id = vr.user_id
            WHERE vr.voucher_code = ?
            ORDER BY vr.redeemed_at
            """,
            (v["code"],),
        )
        v["redemptions"] = [dict(r) for r in await cur.fetchall()]
    return vouchers


async def redeem_voucher(code: str, user_id: str) -> int:
    """Redeem a voucher for a user; returns the new premium_until (epoch ms).

    Extends from max(now, existing premium_until) so stacking a second code
    adds its full duration. Raises VoucherError on any validation failure.
    """
    db = _get_db()
    voucher = await get_voucher(code)
    if voucher is None or voucher["disabled"]:
        raise VoucherError("not_found")

    cur = await db.execute(
        "SELECT COUNT(*), MAX(user_id = ?) FROM voucher_redemptions WHERE voucher_code = ?",
        (user_id, code),
    )
    count, already = await cur.fetchone()
    if already:
        raise VoucherError("already_redeemed")
    if count >= voucher["max_redemptions"]:
        raise VoucherError("exhausted")

    user = await get_user_by_id(user_id)
    if user is None:
        raise VoucherError("not_found")

    now = _now_ms()
    base = max(now, user.get("premium_until") or 0)
    until = base + voucher["duration_days"] * 86_400_000
    await db.execute(
        "INSERT INTO voucher_redemptions (voucher_code, user_id, redeemed_at) VALUES (?, ?, ?)",
        (code, user_id, now),
    )
    await db.execute(
        "UPDATE users SET premium_until = ?, updated_at = ? WHERE id = ?",
        (until, now, user_id),
    )
    await db.commit()
    return until


async def save_refresh_token(
    user_id: str, token_hash: str, expires_at: int,
) -> None:
    db = _get_db()
    await db.execute(
        "INSERT INTO refresh_tokens (user_id, token_hash, expires_at, created_at) VALUES (?, ?, ?, ?)",
        (user_id, token_hash, expires_at, _now_ms()),
    )
    await db.commit()


async def get_refresh_token(token_hash: str) -> dict | None:
    db = _get_db()
    cur = await db.execute(
        "SELECT * FROM refresh_tokens WHERE token_hash = ? AND revoked = 0 AND expires_at > ?",
        (token_hash, _now_ms()),
    )
    row = await cur.fetchone()
    return dict(row) if row else None


async def revoke_refresh_token(token_hash: str) -> None:
    db = _get_db()
    await db.execute(
        "UPDATE refresh_tokens SET revoked = 1 WHERE token_hash = ?", (token_hash,),
    )
    await db.commit()


async def delete_user_account(user_id: str) -> dict:
    """Permanently delete a user and all their content.

    Conversations cascade messages/uploads/shares (FK); the user row cascades
    refresh_tokens and tombstones report_purchases (user_id SET NULL — the
    purchase rows are financial history, Stripe keeps the canonical copy).
    request_logs hold raw message text → deleted; llm_calls hold only token
    counts → unlinked. Upload files on disk are removed best-effort AFTER the
    commit so a filesystem failure can't leave dangling DB rows.

    Only rows with user_id = ? are touched — legacy user_id IS NULL rows
    (pre-auth data) are shared, not this user's.
    """
    conn = _get_db()
    cur = await conn.execute(
        "SELECT id FROM conversations WHERE user_id = ?", (user_id,)
    )
    conv_ids = [r["id"] for r in await cur.fetchall()]

    cur = await conn.execute(
        "SELECT pdf_path FROM report_renders WHERE user_id = ? AND pdf_path IS NOT NULL", (user_id,),
    )
    report_files = [r["pdf_path"] for r in await cur.fetchall()]

    await conn.execute("DELETE FROM conversations WHERE user_id = ?", (user_id,))
    # Saved lots (with their private notes) and searches: the FK cascades too, but say it here (Item 119).
    await conn.execute("DELETE FROM saved_lots WHERE user_id = ?", (user_id,))
    await conn.execute("DELETE FROM saved_searches WHERE user_id = ?", (user_id,))
    # Quota counters (Item 120) and free clarifications (Item 135): counts only, keyed by the account.
    await conn.execute("DELETE FROM usage_counters WHERE subject IN (?, ?)", (f"user:{user_id}", f"clar:user:{user_id}"))
    # The free Deep analysis stays recorded under the identities' HMACs (Item 123); the account's own row goes.
    await conn.execute("DELETE FROM entitlement_uses WHERE subject = ?", (f"user:{user_id}",))
    # Deep analysis projects (Item 124): the FK cascades too, but say it here.
    await conn.execute("DELETE FROM deep_projects WHERE user_id = ?", (user_id,))
    # Lot corrections (Item 129): the FK cascades too, but say it here.
    await conn.execute("DELETE FROM lot_corrections WHERE user_id = ?", (user_id,))
    await conn.execute("DELETE FROM report_renders WHERE user_id = ?", (user_id,))
    # The MCP connector (Item 141+): codes, tokens and call log rows (no foreign key, so say it here).
    await conn.execute("DELETE FROM oauth_codes WHERE user_id = ?", (user_id,))
    await conn.execute("DELETE FROM oauth_tokens WHERE user_id = ?", (user_id,))
    await conn.execute("DELETE FROM mcp_calls WHERE user_id = ?", (user_id,))
    # Distinct lots opened today (Item 150): hashes only, but the account's.
    await conn.execute("DELETE FROM lot_opens WHERE user_id IN (?, ?)", (user_id, f"site:user:{user_id}"))
    await conn.execute("DELETE FROM events WHERE user_id = ?", (user_id,))
    await conn.execute("DELETE FROM request_logs WHERE user_id = ?", (user_id,))
    await conn.execute(
        "UPDATE llm_calls SET user_id = NULL WHERE user_id = ?", (user_id,)
    )
    await conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
    await conn.commit()

    import shutil
    settings = get_settings()
    for conv_id in conv_ids:
        try:
            upload_dir = settings.upload_dir / conv_id
            if upload_dir.is_dir():
                shutil.rmtree(upload_dir)
        except Exception:
            pass

    # The user's stored report PDFs (the purchase rows stay, tombstoned, as financial history). Best-effort,
    # after the commit, like the uploads: a filesystem failure must not leave dangling rows.
    root = settings.report_store_dir
    for rel in report_files:
        try:
            f = root / rel
            f.unlink(missing_ok=True)
            if f.parent != root and f.parent.is_dir() and not any(f.parent.iterdir()):
                f.parent.rmdir()
        except Exception:
            pass

    return {"conversations_deleted": len(conv_ids), "report_files_deleted": len(report_files)}


# ---------------------------------------------------------------------------
# Report purchases (a la carte)
# ---------------------------------------------------------------------------


async def save_report_purchase(
    user_id: str,
    stripe_session_id: str,
    address: str | None,
    lat: float,
    lon: float,
    amount_cents: int = 2500,
    pin: str | None = None,
) -> int:
    """Insert a pending report purchase. Returns the row id."""
    conn = _get_db()
    cur = await conn.execute(
        """
        INSERT INTO report_purchases
          (user_id, stripe_session_id, address, lat, lon, amount_cents, status, created_at, pin)
        VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?)
        """,
        (user_id, stripe_session_id, address, round(lat, 4), round(lon, 4),
         amount_cents, _now_ms(), pin),
    )
    await conn.commit()
    return cur.lastrowid  # type: ignore[return-value]


async def complete_report_purchase(
    stripe_session_id: str, payment_intent: str | None = None,
) -> dict | None:
    """Mark a purchase as completed. Idempotent — no-op if already completed.

    The returned row carries `newly_completed`: False on a repeat call (Stripe
    retries webhooks), so callers can avoid double-counting the purchase.
    """
    conn = _get_db()
    cur = await conn.execute(
        "SELECT * FROM report_purchases WHERE stripe_session_id = ?",
        (stripe_session_id,),
    )
    row = await cur.fetchone()
    if not row:
        return None
    if row["status"] == "completed":
        return {**dict(row), "newly_completed": False}
    await conn.execute(
        """
        UPDATE report_purchases
        SET status = 'completed', stripe_payment_intent = ?, completed_at = ?
        WHERE stripe_session_id = ? AND status = 'pending'
        """,
        (payment_intent, _now_ms(), stripe_session_id),
    )
    await conn.commit()
    cur = await conn.execute(
        "SELECT * FROM report_purchases WHERE stripe_session_id = ?",
        (stripe_session_id,),
    )
    row = await cur.fetchone()
    return {**dict(row), "newly_completed": True} if row else None


async def has_purchased_report(
    user_id: str, lat: float, lon: float, pin: str | None = None,
) -> bool:
    """Check if user has a completed purchase for this parcel.

    PIN is the primary entitlement key. The coordinate clause is retained
    permanently so legacy pin-less purchase rows stay entitled (no backfill);
    pin=NULL rows never match the pin clause (SQL NULL comparison), so they
    fall through to the coordinate match.
    """
    conn = _get_db()
    cur = await conn.execute(
        """
        SELECT 1 FROM report_purchases
        WHERE user_id = ?
          AND (pin = ?
               OR (ROUND(lat, 4) = ROUND(?, 4) AND ROUND(lon, 4) = ROUND(?, 4)))
          AND status = 'completed'
        LIMIT 1
        """,
        (user_id, pin, lat, lon),
    )
    return await cur.fetchone() is not None


async def find_report_purchase(
    user_id: str, lat: float, lon: float, pin: str | None = None,
) -> int | None:
    """The id of the user's newest completed purchase for this parcel, by the same rule as
    ``has_purchased_report`` (PIN first, legacy coordinates second), or None."""
    conn = _get_db()
    cur = await conn.execute(
        """
        SELECT id FROM report_purchases
        WHERE user_id = ?
          AND (pin = ?
               OR (ROUND(lat, 4) = ROUND(?, 4) AND ROUND(lon, 4) = ROUND(?, 4)))
          AND status = 'completed'
        ORDER BY completed_at DESC
        LIMIT 1
        """,
        (user_id, pin, lat, lon),
    )
    row = await cur.fetchone()
    return row["id"] if row else None


class OriginalExists(Exception):
    """A purchase's original is already stored (the partial unique index refused a second)."""


def _report_dir(purchase_id: int) -> Path:
    return get_settings().report_store_dir / str(purchase_id)


async def get_original_render(purchase_id: int) -> dict | None:
    """The stored original's row (``rendered_at``, ``pdf_path``, ``pdf_sha256``...), or None."""
    conn = _get_db()
    cur = await conn.execute(
        "SELECT * FROM report_renders WHERE purchase_id = ? AND kind = 'original' LIMIT 1", (purchase_id,),
    )
    row = await cur.fetchone()
    return dict(row) if row else None


def read_original_pdf(row: dict) -> bytes | None:
    """The stored original's bytes, verified against the hash recorded when it was written. None when the
    file is gone or does not match: an original we cannot prove is intact is never served as one."""
    import hashlib

    try:
        data = (get_settings().report_store_dir / row["pdf_path"]).read_bytes()
    except (OSError, KeyError, TypeError):
        return None
    return data if hashlib.sha256(data).hexdigest() == row.get("pdf_sha256") else None


async def record_render(
    *, user_id: str | None, purchase_id: int | None, pin: str | None, lat: float, lon: float, kind: str,
    facts: dict, vintages: list[dict] | None, language: str, pdf: bytes | None = None,
) -> int:
    """Record one report render. Only a purchase's ORIGINAL keeps its PDF (``pdf`` is ignored for any other
    kind); every render keeps its facts and data dates. Raises ``OriginalExists`` when the purchase already has
    an original. The file is written first under a temporary name and renamed after the row is in, so a
    refused or failed insert leaves no stray file and a row never points at a missing one."""
    import asyncio
    import hashlib
    import os

    rendered_at = _now_ms()
    path = digest = None
    size = None
    tmp: Path | None = None
    final: Path | None = None
    if kind == "original" and purchase_id is not None and pdf:
        final = _report_dir(purchase_id) / f"{rendered_at}.pdf"
        tmp = final.with_suffix(".pdf.tmp")
        digest, size = hashlib.sha256(pdf).hexdigest(), len(pdf)
        path = f"{purchase_id}/{final.name}"

        def write() -> None:
            final.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_bytes(pdf)

        await asyncio.get_running_loop().run_in_executor(None, write)
    conn = _get_db()
    try:
        cur = await conn.execute(
            """
            INSERT INTO report_renders
              (purchase_id, user_id, pin, lat, lon, kind, rendered_at, facts_json, vintages_json,
               pdf_path, pdf_sha256, pdf_bytes, language)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (purchase_id, user_id, pin, round(lat, 4), round(lon, 4), kind, rendered_at,
             json.dumps(facts, separators=(",", ":")), json.dumps(vintages) if vintages is not None else None,
             path, digest, size, language),
        )
        await conn.commit()
    except aiosqlite.IntegrityError as exc:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
        if kind == "original":
            raise OriginalExists(str(purchase_id)) from exc
        raise
    except BaseException:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
        raise
    if tmp is not None and final is not None:
        os.replace(tmp, final)
    return cur.lastrowid  # type: ignore[return-value]


async def get_purchase_originals(user_id: str) -> dict[int, dict]:
    """``{purchase_id: {"rendered_at", "available"}}`` for the user's stored originals, for the settings list.
    ``available`` is whether the file is still there (hash not re-checked here: that happens on download)."""
    conn = _get_db()
    cur = await conn.execute(
        """
        SELECT purchase_id, rendered_at, pdf_path FROM report_renders
        WHERE user_id = ? AND kind = 'original' AND purchase_id IS NOT NULL
        """,
        (user_id,),
    )
    root = get_settings().report_store_dir
    return {
        r["purchase_id"]: {"rendered_at": r["rendered_at"], "available": bool(r["pdf_path"]) and (root / r["pdf_path"]).is_file()}
        for r in await cur.fetchall()
    }


async def get_purchase_original_facts(user_id: str) -> dict[int, dict]:
    """``{purchase_id: snapshot}`` of each stored original's facts, for the settings "since your report" flags.
    The snapshot gets the render's own point when it kept none."""
    conn = _get_db()
    cur = await conn.execute(
        """
        SELECT purchase_id, facts_json, lat, lon, pin FROM report_renders
        WHERE user_id = ? AND kind = 'original' AND purchase_id IS NOT NULL
        """,
        (user_id,),
    )
    out: dict[int, dict] = {}
    for r in await cur.fetchall():
        try:
            snap = json.loads(r["facts_json"])
        except (TypeError, ValueError):
            continue
        if isinstance(snap, dict):
            snap.setdefault("pin", r["pin"])
            if snap.get("lat") is None or snap.get("lon") is None:
                snap["lat"], snap["lon"] = r["lat"], r["lon"]
            out[r["purchase_id"]] = snap
    return out


async def get_message_facts(conv_id: str) -> list[dict]:
    """Every message of a conversation with what a "since then" check needs: ``position``, ``role``,
    ``created_at``, the stored ``facts`` (or None), and the ``context`` / ``plan`` it can be rebuilt from."""
    conn = _get_db()
    cur = await conn.execute(
        "SELECT position, role, created_at, facts_json, context_json, plan_json FROM messages "
        "WHERE conversation_id = ? ORDER BY position",
        (conv_id,),
    )
    out = []
    for r in await cur.fetchall():
        def parse(raw):
            try:
                return json.loads(raw) if raw else None
            except ValueError:
                return None

        out.append({
            "index": len(out), "role": r["role"], "created_at": r["created_at"], "facts": parse(r["facts_json"]),
            "context": parse(r["context_json"]) if r["role"] == "assistant" else None,
            "plan": parse(r["plan_json"]) if r["role"] == "assistant" else None,
        })
    return out


async def get_fact_check(key: str, day: str) -> dict | None:
    """Today's facts for a parcel, as kept by the first check of the day."""
    conn = _get_db()
    cur = await conn.execute("SELECT current_json FROM fact_checks WHERE check_key = ? AND day = ?", (key, day))
    row = await cur.fetchone()
    if row is None:
        return None
    try:
        return json.loads(row["current_json"])
    except ValueError:
        return None


async def put_fact_check(key: str, day: str, current: dict) -> None:
    """Keep today's facts for a parcel (a day's first complete check wins) and drop rows older than a week."""
    conn = _get_db()
    await conn.execute(
        "INSERT OR IGNORE INTO fact_checks (check_key, day, current_json, created_at) VALUES (?, ?, ?, ?)",
        (key, day, json.dumps(current, separators=(",", ":")), _now_ms()),
    )
    await conn.execute("DELETE FROM fact_checks WHERE day < date(?, '-7 day')", (day,))
    await conn.commit()


async def get_user_report_purchases(user_id: str) -> list[dict]:
    """Return all completed report purchases for a user."""
    conn = _get_db()
    cur = await conn.execute(
        """
        SELECT id, address, pin, lat, lon, amount_cents, created_at, completed_at
        FROM report_purchases
        WHERE user_id = ? AND status = 'completed'
        ORDER BY completed_at DESC
        """,
        (user_id,),
    )
    return [dict(r) for r in await cur.fetchall()]


# ---------------------------------------------------------------------------
# Usage analytics
# ---------------------------------------------------------------------------

async def add_subscriber(email: str, source: str | None = None) -> bool:
    """Store a newsletter subscriber. Returns True if newly added."""
    db = _get_db()
    cur = await db.execute(
        "INSERT OR IGNORE INTO subscribers (email, source, created_at) VALUES (?, ?, ?)",
        (email.strip().lower(), source, _now_ms()),
    )
    await db.commit()
    return cur.rowcount > 0


async def save_events(events: list[dict]) -> None:
    """Batch-insert analytics events. Never raises — logs on failure."""
    try:
        db = _get_db()
        now = _now_ms()
        await db.executemany(
            """
            INSERT INTO events
              (session_id, visitor_id, user_id, event_name, event_data, page, address, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    e["session_id"],
                    e.get("visitor_id"),
                    e.get("user_id"),
                    e["event_name"],
                    json.dumps(e["event_data"]) if e.get("event_data") else None,
                    e.get("page"),
                    e.get("address"),
                    e.get("timestamp") or now,
                )
                for e in events
            ],
        )
        await db.commit()
    except Exception:
        log.exception("Failed to save %d analytics events", len(events))


async def get_engagement_stats(period: str) -> dict:
    """Return engagement metrics for the admin dashboard."""
    db = _get_db()
    cutoff = _period_cutoff_ms(period)
    ts_filter = "AND created_at >= ?" if cutoff else ""
    where = "WHERE created_at >= ?" if cutoff else ""
    params: tuple = (cutoff,) if cutoff else ()

    def _ev_params(event_name: str) -> tuple:
        return (event_name, cutoff) if cutoff else (event_name,)

    ev_where = f"WHERE event_name = ? {ts_filter}"

    async def _counts_by(event_name: str, json_path: str) -> dict:
        cur = await db.execute(
            f"""
            SELECT json_extract(event_data, ?) as k, COUNT(*) as cnt
            FROM events {ev_where}
            GROUP BY k ORDER BY cnt DESC
            """,
            (json_path, *_ev_params(event_name)),
        )
        return {r["k"]: r["cnt"] for r in await cur.fetchall()}

    investigate_clicks = await _counts_by("investigate_click", "$.card_name")
    hero_address_submits = await _counts_by("hero_address_submit", "$.source")
    hero_librarian_clicks = await _counts_by("hero_librarian_click", "$.source")
    scorecard_bridge_clicks = await _counts_by("scorecard_bridge_click", "$.source")

    # Simple counts
    counts = {}
    for ev_name in ("report_cta_click", "chat_message_sent", "page_view", "sample_report_click"):
        cur = await db.execute(
            f"SELECT COUNT(*) as cnt FROM events {ev_where}",
            _ev_params(ev_name),
        )
        counts[ev_name] = (await cur.fetchone())["cnt"]

    # Report purchases (from existing table, same period)
    rp_where = "WHERE status = 'completed'" + (
        " AND completed_at >= ?" if cutoff else ""
    )
    cur = await db.execute(
        f"SELECT COUNT(*) as cnt FROM report_purchases {rp_where}",
        params,
    )
    report_purchases_count = (await cur.fetchone())["cnt"]

    # Unique visitors
    cur = await db.execute(
        f"SELECT COUNT(DISTINCT visitor_id) as cnt FROM events {where}",
        params,
    )
    unique_visitors = (await cur.fetchone())["cnt"]

    # Returning visitors (2+ sessions on different days)
    cur = await db.execute(
        f"""
        SELECT COUNT(*) as cnt FROM (
            SELECT visitor_id FROM events {where}
            GROUP BY visitor_id
            HAVING COUNT(DISTINCT created_at / 86400000) >= 2
        )
        """,
        params,
    )
    returning_visitors = (await cur.fetchone())["cnt"]

    # Avg days between visits for returning visitors
    cur = await db.execute(
        f"""
        SELECT AVG(span_days) as avg_days FROM (
            SELECT visitor_id,
                (MAX(created_at) - MIN(created_at)) / 86400000.0 as span_days
            FROM events {where}
            GROUP BY visitor_id
            HAVING COUNT(DISTINCT created_at / 86400000) >= 2
        )
        """,
        params,
    )
    row = await cur.fetchone()
    avg_days_between = round(row["avg_days"], 1) if row["avg_days"] else None

    # Scorecard → chat conversion
    cur = await db.execute(
        f"""
        SELECT COUNT(DISTINCT visitor_id) as cnt FROM events
        WHERE event_name = 'page_view' AND page = '/scorecard' {ts_filter}
        """,
        params,
    )
    scorecard_visitors = (await cur.fetchone())["cnt"]

    cur = await db.execute(
        f"""
        SELECT COUNT(*) as cnt FROM (
            SELECT visitor_id FROM events
            WHERE event_name = 'page_view' AND page = '/scorecard' {ts_filter}
            INTERSECT
            SELECT visitor_id FROM events
            WHERE event_name = 'chat_message_sent' {ts_filter}
        )
        """,
        params + params,
    )
    scorecard_and_chat = (await cur.fetchone())["cnt"]
    scorecard_to_chat_rate = (
        round(scorecard_and_chat / scorecard_visitors, 3)
        if scorecard_visitors > 0
        else None
    )

    # Return rate by behavior: investigate users vs non-investigate users
    cur = await db.execute(
        f"""
        SELECT
            CASE WHEN inv.visitor_id IS NOT NULL THEN 'investigated' ELSE 'not_investigated' END as behavior,
            COUNT(*) as total,
            SUM(CASE WHEN days >= 2 THEN 1 ELSE 0 END) as returned
        FROM (
            SELECT visitor_id, COUNT(DISTINCT created_at / 86400000) as days
            FROM events {where}
            GROUP BY visitor_id
        ) v
        LEFT JOIN (
            SELECT DISTINCT visitor_id FROM events
            WHERE event_name = 'investigate_click' {ts_filter}
        ) inv ON v.visitor_id = inv.visitor_id
        GROUP BY behavior
        """,
        params + params,
    )
    return_rate_by_behavior = {}
    for r in await cur.fetchall():
        rate = round(r["returned"] / r["total"], 3) if r["total"] > 0 else 0
        return_rate_by_behavior[r["behavior"]] = {
            "total": r["total"],
            "returned": r["returned"],
            "rate": rate,
        }

    # Page views by page
    cur = await db.execute(
        f"""
        SELECT page, COUNT(*) as cnt FROM events {ev_where}
        GROUP BY page ORDER BY cnt DESC
        """,
        _ev_params("page_view"),
    )
    page_views = {r["page"]: r["cnt"] for r in await cur.fetchall()}

    # Acquisition funnel: distinct visitors reaching each step, in order.
    # purchase_completed / subscription_started are webhook-written (never
    # client-ingested), so the last step can't be inflated by a browser.
    async def _distinct_visitors(*event_names: str) -> int:
        placeholders = ",".join("?" for _ in event_names)
        cur = await db.execute(
            f"""
            SELECT COUNT(DISTINCT visitor_id) as cnt FROM events
            WHERE event_name IN ({placeholders}) {ts_filter}
            """,
            (*event_names, *params),
        )
        return (await cur.fetchone())["cnt"]

    funnel = [
        {"step": "visited", "visitors": unique_visitors},
        {"step": "address_entered", "visitors": await _distinct_visitors("hero_address_submit")},
        {"step": "scorecard_viewed", "visitors": await _distinct_visitors("scorecard_view")},
        {"step": "engaged", "visitors": await _distinct_visitors(
            "investigate_click", "chat_message_sent", "report_cta_click")},
        {"step": "checkout_started", "visitors": await _distinct_visitors("checkout_started")},
        {"step": "purchased", "visitors": await _distinct_visitors(
            "purchase_completed", "subscription_started")},
    ]

    # Acquisition channels from visit_start attribution: utm_source, else
    # referrer host, else "direct" — one channel per distinct visitor,
    # taken from their earliest visit_start in the period.
    cur = await db.execute(
        f"""
        SELECT visitor_id, event_data, MIN(created_at) as first_ts FROM events
        WHERE event_name = 'visit_start' {ts_filter}
        GROUP BY visitor_id
        """,
        params,
    )
    from urllib.parse import urlparse
    channels: dict[str, int] = {}
    for r in await cur.fetchall():
        label = "direct"
        try:
            data = json.loads(r["event_data"]) if r["event_data"] else {}
            first_touch = data.get("first_touch") or {}
            utm = data.get("utm_source") or first_touch.get("utm_source")
            ref = data.get("referrer") or first_touch.get("referrer")
            if utm:
                label = f"utm:{utm}"
            elif ref:
                label = urlparse(ref).netloc or "direct"
        except Exception:
            pass
        channels[label] = channels.get(label, 0) + 1
    channels = dict(sorted(channels.items(), key=lambda kv: kv[1], reverse=True))

    return {
        "investigate_clicks": investigate_clicks,
        "hero_address_submits": hero_address_submits,
        "hero_librarian_clicks": hero_librarian_clicks,
        "scorecard_bridge_clicks": scorecard_bridge_clicks,
        "report_cta_clicks": counts["report_cta_click"],
        "sample_report_clicks": counts["sample_report_click"],
        "report_purchases_count": report_purchases_count,
        "chat_messages": counts["chat_message_sent"],
        "unique_visitors": unique_visitors,
        "returning_visitors": returning_visitors,
        "avg_days_between_visits": avg_days_between,
        "scorecard_to_chat_rate": scorecard_to_chat_rate,
        "return_rate_by_behavior": return_rate_by_behavior,
        "page_views": page_views,
        "funnel": funnel,
        "channels": channels,
    }


# ---------------------------------------------------------------------------
# Bulk import (localStorage migration)
# ---------------------------------------------------------------------------

async def import_conversations(
    conversations: list[dict], user_id: str | None = None,
) -> int:
    """Import conversations from localStorage export. Returns count imported."""
    db = _get_db()
    imported = 0

    for conv in conversations:
        cur = await db.execute(
            "SELECT 1 FROM conversations WHERE id = ?", (conv["id"],)
        )
        if await cur.fetchone():
            continue

        await db.execute(
            "INSERT INTO conversations (id, title, user_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (conv["id"], conv.get("title", "Imported"), user_id, conv.get("createdAt", _now_ms()), conv.get("updatedAt", _now_ms())),
        )

        for i, msg in enumerate(conv.get("messages", [])):
            context = msg.get("context")
            await db.execute(
                """
                INSERT INTO messages
                  (conversation_id, role, content, context_json, position, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    conv["id"],
                    msg["role"],
                    msg["content"],
                    json.dumps(context) if context else None,
                    i,
                    conv.get("createdAt", _now_ms()),
                ),
            )
        imported += 1

    await db.commit()
    return imported
