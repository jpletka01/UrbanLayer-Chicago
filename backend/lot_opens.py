"""Distinct lots an account opens per Chicago day, shared by Deep analysis and the MCP connector (decision Item 150).

An anti-scrape limit, not a plan cap: 60 different lots a day (PRD §8, ``deep_analysis.LOTS_PER_DAY`` before it).
A person never meets it; a script walking the city does. One counter for both surfaces, so a script can't get 60
lots through Deep analysis and 60 more through the connector.

Kept in SQLite (schema v26) rather than memory, so a deploy doesn't hand out a fresh 60. No PIN is stored: each
lot is ``HMAC(day key, PIN10)`` under a random key made for that Chicago day, and the key and the day's rows are
deleted after 48 h, after which a stored hash can't be tested against a guessed PIN.

**The site's own counter (Item 170)** lives in the same table under a ``site:`` subject (``site:user:<id>`` or
``site:ip:<keyed hash>``, from ``rate_limit.subject_key``), so it never shares a count with the 60 above: the
Property Profile's routes count distinct lots a visitor opens per Chicago day (``open_site_lot``, limits in
``site_limits``). Its lot is the PIN10, or the rounded point when the PIN is withheld.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from backend import db

LOTS_PER_DAY = 60
KEEP_S = 48 * 3600
_CHICAGO = ZoneInfo("America/Chicago")


def today() -> str:
    return datetime.now(_CHICAGO).date().isoformat()


async def _day_key(conn, day: str, now: int) -> str:
    cur = await conn.execute(
        "INSERT OR IGNORE INTO lot_daily_keys (day, key, created_at) VALUES (?, ?, ?)",
        (day, secrets.token_hex(32), now),
    )
    if cur.rowcount == 1:
        # A new day: drop what is past keeping (the key first, so no old hash can be checked again).
        await conn.execute("DELETE FROM lot_daily_keys WHERE created_at < ?", (now - KEEP_S,))
        await conn.execute("DELETE FROM lot_opens WHERE created_at < ?", (now - KEEP_S,))
    cur = await conn.execute("SELECT key FROM lot_daily_keys WHERE day = ?", (day,))
    return (await cur.fetchone())["key"]


async def open_lot(user_id: str, pin: str, *, limit: int = LOTS_PER_DAY) -> bool:
    """Count ``pin``'s lot (its first 10 digits) for the account today. True when allowed: a lot already opened
    today (or a unit of it) costs nothing, a new one is counted. False for the 61st different lot. One conditional
    insert decides it, so two requests racing at 59 can't both pass."""
    return await _open(user_id, pin[:10], limit)


SITE_PREFIX = "site:"


async def open_site_lot(subject: str, lot: str, *, limit: int) -> bool:
    """The site's distinct-lots counter (Item 170): ``subject`` from ``rate_limit.subject_key``, ``lot`` a PIN10 or
    a rounded point. Same rules as ``open_lot``, its own count."""
    return await _open(SITE_PREFIX + subject, lot, limit)


async def site_opened_today(subject: str) -> int:
    return await opened_today(SITE_PREFIX + subject)


async def _open(user_id: str, lot_id: str, limit: int) -> bool:
    conn = db._get_db()
    now = int(time.time())
    day = today()
    key = await _day_key(conn, day, now)
    lot = hmac.new(bytes.fromhex(key), lot_id.encode(), hashlib.sha256).hexdigest()
    cur = await conn.execute(
        "INSERT OR IGNORE INTO lot_opens (user_id, day, lot_hash, created_at) "
        "SELECT ?, ?, ?, ? WHERE (SELECT COUNT(*) FROM lot_opens WHERE user_id = ? AND day = ?) < ?",
        (user_id, day, lot, now, user_id, day, limit),
    )
    if cur.rowcount == 1:
        await conn.commit()
        return True
    cur = await conn.execute("SELECT 1 FROM lot_opens WHERE user_id = ? AND day = ? AND lot_hash = ?",
                             (user_id, day, lot))
    seen = await cur.fetchone() is not None
    await conn.commit()
    return seen


async def opened_today(user_id: str) -> int:
    conn = db._get_db()
    cur = await conn.execute("SELECT COUNT(*) FROM lot_opens WHERE user_id = ? AND day = ?", (user_id, today()))
    return (await cur.fetchone())[0]
