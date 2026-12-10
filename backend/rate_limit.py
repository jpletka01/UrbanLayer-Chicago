"""Per-user rate limiting + daily API budget cap.

The chat burst guard and spend cap, Saved's per-user limits, and the site's anti-scrape windows (decision Items
163-166): Discovery previews and searches, and the Property Profile's burst guard. In-memory sliding windows (one
uvicorn worker), so a deploy resets them, which is harmless for a burst guard. The site windows key on
``subject_key``: ``user:<id>`` signed in, ``ip:<keyed hash of the /64-bucketed address>`` signed out, so no raw
address is kept even in memory.
"""

from __future__ import annotations

import datetime
import hashlib
import hmac
import ipaddress
import logging
import os
import time
from collections import defaultdict
from dataclasses import dataclass, field

from fastapi import HTTPException, Request

from backend.auth import get_current_user

log = logging.getLogger(__name__)


def _tier_limits() -> dict[str, tuple[int, int]]:
    """(per day, per hour) burst guards, in memory. 0 = off. Since Quotas (Item 120) the allowance itself lives in
    SQLite (`quotas.py`); these only stop a burst, so a reset on deploy is harmless."""
    return {
        "anonymous": (
            int(os.environ.get("RATE_LIMIT_ANON_DAY", "0")),
            int(os.environ.get("RATE_LIMIT_ANON_HOUR", "10")),
        ),
        "free": (0, 10),
        "premium": (0, 30),
        "admin": (0, 0),
    }


@dataclass
class _UserWindow:
    timestamps: list[float] = field(default_factory=list)

    def count_since(self, cutoff: float) -> int:
        self.timestamps = [t for t in self.timestamps if t >= cutoff]
        return len(self.timestamps)

    def record(self) -> None:
        self.timestamps.append(time.time())


_windows: dict[str, _UserWindow] = defaultdict(_UserWindow)
_changes_windows: dict[str, _UserWindow] = defaultdict(_UserWindow)
_saved_windows: dict[str, _UserWindow] = defaultdict(_UserWindow)
_site_windows: dict[str, _UserWindow] = defaultdict(_UserWindow)


def clear_rate_limits() -> None:
    """Clear all in-memory rate limit state. Used by tests."""
    _windows.clear()
    _changes_windows.clear()
    _saved_windows.clear()
    _site_windows.clear()


# Peers allowed to tell us the client's address via X-Real-IP: loopback and the
# private ranges Docker assigns to the compose network. In production the backend
# port is not published, so the only peer that can reach it is the nginx
# container, which overwrites X-Real-IP with the address it derived from
# Cloudflare's CF-Connecting-IP (trusted only from Cloudflare's ranges — see
# frontend/nginx.prod.conf).
_TRUSTED_PROXY_NETS = tuple(
    ipaddress.ip_network(net)
    for net in ("127.0.0.0/8", "::1/128", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")
)


def _parse_ip(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(value.strip())
    except ValueError:
        return None


def client_ip(request: Request) -> str:
    """The caller's IP address.

    X-Forwarded-For is never read: its leftmost entry is whatever the client sent,
    so keying on it let anyone mint a fresh anonymous identity per request.
    X-Real-IP is honoured only when the direct peer is our own reverse proxy.
    """
    peer = request.client.host if request.client else ""
    peer_addr = _parse_ip(peer)
    if peer_addr is not None and any(peer_addr in net for net in _TRUSTED_PROXY_NETS):
        real = _parse_ip(request.headers.get("x-real-ip", ""))
        if real is not None:
            return str(real)
    return peer or "unknown"


def _ip_bucket(ip: str) -> str:
    """Rate-limit bucket for an IP. IPv6 is keyed by /64 — a single subscriber
    typically controls a whole /64, so per-address keys would be trivially rotated."""
    addr = _parse_ip(ip)
    if addr is not None and addr.version == 6:
        return str(ipaddress.ip_network(f"{addr}/64", strict=False))
    return ip


def _get_client_key(request: Request, user: dict | None) -> str:
    if user and user.get("id") != "dev":
        return f"user:{user['id']}"
    return f"ip:{_ip_bucket(client_ip(request))}"


def _get_tier(user: dict | None) -> str:
    if not user or user.get("id") == "dev":
        return "anonymous"
    return user.get("tier", "free")


async def check_rate_limit(request: Request) -> dict | None:
    """Check rate limits for the current request. Returns the user dict.

    Raises HTTPException(429) if the user has exceeded their limits.
    """
    try:
        user = await get_current_user(request)
    except RuntimeError:
        user = None
    tier = _get_tier(user)
    day_limit, hour_limit = _tier_limits().get(tier, (3, 3))

    if day_limit == 0 and hour_limit == 0:
        return user

    key = _get_client_key(request, user)
    window = _windows[key]

    now = time.time()
    day_count = window.count_since(now - 86400)
    hour_count = window.count_since(now - 3600)

    if day_limit and day_count >= day_limit:
        retry_after = 86400 - int(now - min(window.timestamps)) if window.timestamps else 86400
        raise HTTPException(
            status_code=429,
            detail=f"Daily query limit reached ({day_limit}/day). Sign in for higher limits."
            if tier == "anonymous"
            else f"Daily query limit reached ({day_limit}/day).",
            headers={"Retry-After": str(max(retry_after, 60))},
        )

    if hour_limit and hour_count >= hour_limit:
        retry_after = 3600 - int(now - min(t for t in window.timestamps if t >= now - 3600)) if window.timestamps else 3600
        raise HTTPException(
            status_code=429,
            detail=f"Hourly query limit reached ({hour_limit}/hour).",
            headers={"Retry-After": str(max(retry_after, 60))},
        )

    window.record()
    return user


async def _spend_since(cutoff_ms: int) -> float:
    from backend import db as _db
    from backend.llm import estimate_cost

    conn = _db._get_db()
    cur = await conn.execute(
        "SELECT model, SUM(input_tokens) as inp, SUM(output_tokens) as out, "
        "SUM(cache_read_tokens) as cache_read, SUM(cache_create_tokens) as cache_write "
        "FROM llm_calls WHERE created_at >= ? GROUP BY model",
        (cutoff_ms,),
    )
    rows = await cur.fetchall()
    return sum(
        estimate_cost(row["model"], row["inp"] or 0, row["out"] or 0, row["cache_read"] or 0, row["cache_write"] or 0)
        for row in rows
    )


def _budget(name: str, default: str) -> float | None:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return None


async def check_daily_budget(user: dict | None = None, *, now: datetime.datetime | None = None) -> None:
    """Pause chat when today's or this month's model spend (Chicago days and months) reaches its cap: every
    `llm_calls` row counts, whatever its phase (Item 120). Admins are exempt so the owner can still test."""
    if user and user.get("tier") == "admin":
        return
    from backend import db as _db

    try:
        _db._get_db()
    except RuntimeError:
        return
    from zoneinfo import ZoneInfo

    now = (now or datetime.datetime.now(ZoneInfo("America/Chicago"))).astimezone(ZoneInfo("America/Chicago"))
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    first = midnight.replace(day=1)
    daily, monthly = _budget("DAILY_API_BUDGET_USD", "5.00"), _budget("MONTHLY_API_BUDGET_USD", "75.00")
    if daily is not None and await _spend_since(int(midnight.timestamp() * 1000)) >= daily:
        raise HTTPException(status_code=503, detail={"error": "paused", "until": "tomorrow",
                                                     "message": "Daily API budget reached. Service will resume tomorrow."})
    if monthly is not None and await _spend_since(int(first.timestamp() * 1000)) >= monthly:
        raise HTTPException(status_code=503, detail={"error": "paused", "until": "month",
                                                     "message": "Monthly API budget reached. Service will resume on the 1st."})


def check_changes_limit(request: Request, limit: int = 20, window_s: int = 60) -> None:
    """Per-IP limit for the public "since then" endpoint (a shared link is open to anyone). Raises 429."""
    w = _changes_windows[_ip_bucket(client_ip(request))]
    now = time.time()
    if w.count_since(now - window_s) >= limit:
        raise HTTPException(status_code=429, detail="Too many requests.", headers={"Retry-After": str(window_s)})
    w.record()


def check_saved_limit(user_id: str, bucket: str, limit: int, window_s: int = 60) -> None:
    """Per-user limit for Saved (Item 119): writes, and the "what changed" checks that call the City and the
    County. Keyed by the account, not the IP (every Saved route needs a signed-in user). Raises 429."""
    w = _saved_windows[f"{bucket}:{user_id}"]
    now = time.time()
    if w.count_since(now - window_s) >= limit:
        raise HTTPException(status_code=429, detail="Too many requests.", headers={"Retry-After": str(window_s)})
    w.record()


# ── The site's anti-scrape limits (decision Items 168-171) ──────────────────────────────────────────────────────
# A person browsing never meets these; a script does. Free behavior is otherwise unchanged (Item 57: free sees
# every dot and every preview).

def _ip_subject_key() -> bytes:
    from backend.auth import _jwt_secret

    return hashlib.sha256(("site-limits-ip:" + _jwt_secret()).encode()).digest()


def subject_key(request: Request, user: dict | None) -> str:
    """Who a site limit counts: ``user:<id>`` signed in, else ``ip:<HMAC of the /64-bucketed address>`` under its
    own key (the pattern of ``corrections.ip_hash``). Never a raw address. The development stand-in user counts by
    network, like ``_get_client_key``."""
    if user and user.get("id") and user.get("id") != "dev":
        return f"user:{user['id']}"
    mac = hmac.new(_ip_subject_key(), _ip_bucket(client_ip(request)).encode(), hashlib.sha256).hexdigest()[:32]
    return f"ip:{mac}"


def check_site_window(subject: str, bucket: str, rules: tuple[tuple[int, int], ...], error: str) -> None:
    """Refuse with 429 when ``subject`` has made ``limit`` calls of ``bucket`` within any rule's ``window_s``;
    otherwise record this call. The detail is ``{error, retry_after_s}``, with ``Retry-After`` to match."""
    w = _site_windows[f"{bucket}:{subject}"]
    now = time.time()
    w.count_since(now - max(window_s for _, window_s in rules))  # trims to the longest window only
    for limit, window_s in rules:
        inside = [t for t in w.timestamps if t >= now - window_s]
        if limit and len(inside) >= limit:
            # Free again once the oldest call in this window leaves it.
            retry = max(1, int(window_s - (now - inside[-limit])) + 1)
            raise HTTPException(status_code=429, detail={"error": error, "retry_after_s": retry},
                                headers={"Retry-After": str(retry)})
    w.record()


async def _user_or_none(request: Request) -> dict | None:
    try:
        return await get_current_user(request)
    except RuntimeError:  # no database (unit tests): signed out
        return None


def site_limit(bucket: str, rules: tuple[tuple[int, int], ...], error: str):
    """A FastAPI dependency for one site window; admins are exempt."""
    async def dep(request: Request) -> None:
        user = await _user_or_none(request)
        if user and user.get("tier") == "admin" and user.get("id") != "dev":
            return
        check_site_window(subject_key(request, user), bucket, rules, error)

    return dep


# Discovery (Item 169): a dot's preview 200 an hour + 60 a minute; a search (``/search`` and ``/search/pins``
# together) 120 a minute: zoomed in, the map asks one search per settled pan (350 ms debounce, aborted ones still
# arrive), so a person panning steadily can reach 40-60 a minute. A row's details come only from previews.
DISCOVERY_PREVIEW_RULES = ((60, 60), (200, 3600))
DISCOVERY_SEARCH_RULES = ((120, 60),)
discovery_preview_limit = site_limit("discovery_preview", DISCOVERY_PREVIEW_RULES, "too_many_previews")
discovery_search_limit = site_limit("discovery_search", DISCOVERY_SEARCH_RULES, "too_many_searches")
