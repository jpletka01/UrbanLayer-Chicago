"""The Property Profile's anti-scrape limits (decision Items 168, 170).

A person browsing never meets these; a script walking the city does ("free tier never punished"). Enforced in the
HTTP route handlers only (``/api/profile/overview``, ``/api/scorecard``, ``/api/scorecard/first``, and the burst
guard on ``/api/profile/part/*``), never inside ``main._scorecard_payload``: chat grounding, the report and the MCP
connector call the payload directly and keep their own limits.

  distinct lots a Chicago day   signed out 100 per network, signed in 300, Pro 1,000, admin exempt
                                (``SITE_LOTS_ANON_DAY`` / ``SITE_LOTS_FREE_DAY`` / ``SITE_LOTS_PRO_DAY``)
  burst                         30 a minute on the three resolving routes, 120 a minute on the late parts

A lot is counted once a day, after resolution, by its PIN10 (or the point rounded to 4 decimals, about 11 m, when
the PIN is withheld), in SQLite (``lot_opens`` under a ``site:`` subject: a keyed hash per day, gone after 48 h),
so a deploy doesn't hand out a fresh allowance. Opening the same lot again, or its late parts, costs nothing.
"""

from __future__ import annotations

import os
import re
from datetime import datetime, timedelta

from fastapi import HTTPException, Request

from backend import lot_opens, quotas
from backend.rate_limit import _user_or_none, check_site_window, subject_key

RESOLVE_BURST = ((30, 60),)
PART_BURST = ((120, 60),)


def limits() -> dict[str, int]:
    """Distinct lots a Chicago day per plan, read from the environment each time (a change needs a restart)."""
    return {
        "anonymous": int(os.environ.get("SITE_LOTS_ANON_DAY", "100")),
        "free": int(os.environ.get("SITE_LOTS_FREE_DAY", "300")),
        "pro": int(os.environ.get("SITE_LOTS_PRO_DAY", "1000")),
    }


def _plan(user: dict | None) -> str:
    if not user or user.get("id") == "dev":
        return "anonymous"
    return quotas.plan_of(user)


def resets_at(now: datetime | None = None) -> str:
    """The next midnight in Chicago, when the day's count starts again (ISO 8601 with its offset)."""
    now = (now or datetime.now(quotas.CHICAGO)).astimezone(quotas.CHICAGO)
    tomorrow = (now + timedelta(days=1)).date()
    return datetime(tomorrow.year, tomorrow.month, tomorrow.day, tzinfo=quotas.CHICAGO).isoformat()


def lot_id(rl) -> str:
    """What one lot is for the count: its PIN10, else its point rounded to about 11 m."""
    digits = re.sub(r"\D", "", rl.pin or "")
    if len(digits) >= 10:
        return digits[:10]
    return f"pt:{rl.lat:.4f},{rl.lon:.4f}"


async def guard_resolving(request: Request | None) -> dict | None:
    """The burst guard for a route that resolves a parcel; returns the visitor (None signed out). Admin exempt.
    No request = an internal call: nothing is limited."""
    if request is None:
        return None
    user = await _user_or_none(request)
    if _plan(user) != "admin":
        check_site_window(subject_key(request, user), "profile_resolve", RESOLVE_BURST, "too_many_requests")
    return user


async def guard_part(request: Request | None) -> None:
    if request is None:
        return
    user = await _user_or_none(request)
    if _plan(user) != "admin":
        check_site_window(subject_key(request, user), "profile_part", PART_BURST, "too_many_requests")


async def count_lot(request: Request | None, user: dict | None, rl) -> None:
    """Count the resolved lot for this visitor today, or raise 429 ``lots_per_day``. Admin exempt; no request (an
    internal call) or no database (unit tests) counts nothing."""
    if request is None:
        return
    plan = _plan(user)
    if plan == "admin":
        return
    limit = limits()[plan]
    subject = subject_key(request, user)
    try:
        allowed = await lot_opens.open_site_lot(subject, lot_id(rl), limit=limit)
    except RuntimeError:  # no database
        return
    if not allowed:
        raise HTTPException(status_code=429, detail={
            "error": "lots_per_day", "limit": limit, "resets_at": resets_at(), "signed_in": plan != "anonymous",
        })
