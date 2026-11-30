"""The connector's per-user and global limits (PRD §8; decision Item 149).

| Limit | Value | Kept |
|---|---|---|
| Calls at once, per user | 3 | memory |
| Calls a minute, per user | 30 | memory |
| Units a Chicago day / month, per user | 300 / 3,000 | SQLite: ``mcp_calls.units`` + what running calls reserved |
| Screened addresses a day, per user | 200 (10 a call) | SQLite: ``screen_parcels`` rows' units + reserved |
| Distinct full Profiles a day, per user | 60, shared with Deep analysis | SQLite: ``backend.lot_opens`` |
| Cold Profile builds at once, everyone | 4 | memory |

Units: a lookup, a screened address or a code call is 1; a Profile already built is 1, a cold one 5. Memory is
right for the short windows: production runs one uvicorn worker, and a deploy resetting a minute's count costs
nothing. The day and month windows are Chicago calendar days and months, read from the call log, so a deploy
doesn't hand out a fresh allowance. A call is checked against what it will cost before it runs (its units are
reserved while it runs, so three calls at once can't each see room for themselves alone).
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from backend import db

CONCURRENT_PER_USER = 3
CALLS_PER_MINUTE = 30
UNITS_PER_DAY = 300
UNITS_PER_MONTH = 3000
SCREEN_PER_DAY = 200
SCREEN_PER_CALL = 10
COLD_BUILDS = 4

UNIT_LOOKUP = 1
UNIT_PROFILE_WARM = 1
UNIT_PROFILE_COLD = 5

_CHICAGO = ZoneInfo("America/Chicago")


class LimitReached(Exception):
    """A limit refused the call. ``code`` is logged as the error class; ``message`` goes to the model."""

    def __init__(self, code: str, message: str, retry_after_s: int | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retry_after_s = retry_after_s


_active: dict[str, int] = {}
_minute: dict[str, deque] = {}
_reserved_units: dict[str, int] = {}
_reserved_screened: dict[str, int] = {}
_cold = 0


def reset() -> None:
    """Tests."""
    global _cold
    _active.clear()
    _minute.clear()
    _reserved_units.clear()
    _reserved_screened.clear()
    _cold = 0


def _bounds(now: float) -> tuple[int, int, int]:
    """(start of today, start of this month, start of tomorrow) as epoch seconds, Chicago time."""
    local = datetime.fromtimestamp(now, _CHICAGO)
    day = local.replace(hour=0, minute=0, second=0, microsecond=0)
    month = day.replace(day=1)
    tomorrow = (day + timedelta(days=1, hours=2)).replace(hour=0)  # safe across a DST change
    return int(day.timestamp()), int(month.timestamp()), int(tomorrow.timestamp())


async def _used(user_id: str, since: int, tool: str | None = None) -> int:
    conn = db._get_db()
    if tool:
        cur = await conn.execute(
            "SELECT COALESCE(SUM(units), 0) FROM mcp_calls WHERE user_id = ? AND created_at >= ? AND tool = ?",
            (user_id, since, tool))
    else:
        cur = await conn.execute("SELECT COALESCE(SUM(units), 0) FROM mcp_calls WHERE user_id = ? AND created_at >= ?",
                                 (user_id, since))
    return int((await cur.fetchone())[0])


@dataclass
class Ticket:
    """A running call's place in the limits. ``units`` is what the call log will record; a tool may lower it
    (a Profile that turned out to be built already) before ``end``."""
    user_id: str
    units: int
    screened: int = 0
    reserved: int = 0
    ended: bool = False

    def end(self) -> None:
        if self.ended:
            return
        self.ended = True
        _active[self.user_id] = max(0, _active.get(self.user_id, 0) - 1)
        _reserved_units[self.user_id] = max(0, _reserved_units.get(self.user_id, 0) - self.reserved)
        _reserved_screened[self.user_id] = max(0, _reserved_screened.get(self.user_id, 0) - self.screened)


async def begin(user_id: str, *, units: int, screened: int = 0, now: float | None = None) -> Ticket:
    """Admit one call that will cost ``units`` (and screen ``screened`` addresses), or raise ``LimitReached``.
    The database reads come first; the checks and the reservation after them run with no await between, so two
    calls can't both take the last of an allowance."""
    now = time.time() if now is None else now
    day_start, month_start, tomorrow = _bounds(now)
    used_day = await _used(user_id, day_start)
    used_month = await _used(user_id, month_start)
    screened_day = await _used(user_id, day_start, "screen_parcels") if screened else 0

    if _active.get(user_id, 0) >= CONCURRENT_PER_USER:
        raise LimitReached("concurrent", f"UrbanLayer answers {CONCURRENT_PER_USER} calls at once per account. "
                                         "Wait for one to finish, then try again.", retry_after_s=5)
    q = _minute.setdefault(user_id, deque())
    while q and now - q[0] >= 60:
        q.popleft()
    if len(q) >= CALLS_PER_MINUTE:
        raise LimitReached("per_minute", f"UrbanLayer answers {CALLS_PER_MINUTE} calls a minute per account.",
                           retry_after_s=max(1, int(60 - (now - q[0])) + 1))
    reserved = _reserved_units.get(user_id, 0)
    to_midnight = max(1, tomorrow - int(now))
    if used_day + reserved + units > UNITS_PER_DAY:
        raise LimitReached("daily_units", f"This account has used its {UNITS_PER_DAY} UrbanLayer units for today "
                                          "(Chicago time). It resets at midnight.", retry_after_s=to_midnight)
    if used_month + reserved + units > UNITS_PER_MONTH:
        raise LimitReached("monthly_units", f"This account has used its {UNITS_PER_MONTH:,} UrbanLayer units for "
                                            "this month. It resets on the 1st (Chicago time).")
    if screened and screened_day + _reserved_screened.get(user_id, 0) + screened > SCREEN_PER_DAY:
        left = max(0, SCREEN_PER_DAY - screened_day - _reserved_screened.get(user_id, 0))
        raise LimitReached("daily_screened", f"UrbanLayer screens {SCREEN_PER_DAY} addresses a day per account; "
                                             f"{left} are left today. A longer list is a job for Discovery on "
                                             "the site.", retry_after_s=to_midnight)

    _active[user_id] = _active.get(user_id, 0) + 1
    q.append(now)
    _reserved_units[user_id] = reserved + units
    _reserved_screened[user_id] = _reserved_screened.get(user_id, 0) + screened
    return Ticket(user_id=user_id, units=units, screened=screened, reserved=units)


# --- Cold Profile builds, everyone ---------------------------------------------------------------------------


def take_cold_slot() -> bool:
    """One of the 4 cold builds the connector may run at once (one worker serves the whole site). False = all
    taken; the caller says so and nothing is built."""
    global _cold
    if _cold >= COLD_BUILDS:
        return False
    _cold += 1
    return True


def give_cold_slot() -> None:
    global _cold
    _cold = max(0, _cold - 1)


def cold_builds() -> int:
    return _cold
