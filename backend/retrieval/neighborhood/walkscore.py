"""Walk Score, Transit Score, and Bike Score from the Walk Score API.

``None`` only means the feature is off (no API key). Every answer that isn't a score (a failed request,
"still calculating", quota, a bad key, any other status) raises ``WalkScoreError``, so the Profile says the
score wasn't checked instead of dropping the tile (decision Item 65).

**Nothing here is cached.** Walk Score's Services Terms of Use forbid caching or otherwise storing any Walk
Score content without its written consent, so every call asks the API (5,000 calls a day on the free key).
A score used to be kept in memory for 48 hours. The Profile asks once per view: the Overview fetches it and
the Neighborhood part keeps that answer instead of asking again (``profile_parts``).

**A daily guard (Item 167):** each call first takes one from an atomic per-Chicago-day counter in SQLite
(``usage_counters``, subject ``svc:walkscore``, the ``quotas`` upsert). Past ``WALKSCORE_DAILY_CAP`` (4,500 of the
key's 5,000) it raises ``WalkScoreError`` without asking, so the score shows as "not checked", never a wrong value,
and one script can't use the key up for everyone. Every caller goes through it. No database (unit tests, scripts)
= no counting.
"""

import logging
import os

import httpx

from backend.config import get_settings
from backend.models import WalkScoreSummary

log = logging.getLogger(__name__)


class WalkScoreError(RuntimeError):
    """Walk Score gave no score: "not checked", never "no score"."""


WALKSCORE_API_URL = "https://api.walkscore.com/score"
GUARD_SUBJECT = "svc:walkscore"


def daily_cap() -> int:
    return int(os.environ.get("WALKSCORE_DAILY_CAP", "4500"))


async def _take_call() -> bool:
    """One call from today's allowance; True when taken (or when there is no database to count in)."""
    from backend import quotas

    cap = daily_cap()
    try:
        if cap <= 0:  # the upsert inserts a first row unchecked, so 0 is refused here
            quotas.db._get_db()
            return False
        return await quotas._take(GUARD_SUBJECT, quotas.day_period(), cap)
    except RuntimeError:  # no database
        return True


async def fetch_walkscore(
    lat: float,
    lon: float,
    address: str,
    *,
    client: httpx.AsyncClient | None = None,
) -> WalkScoreSummary | None:
    api_key = get_settings().walkscore_api_key
    if not api_key:
        return None
    if not await _take_call():
        log.warning("walkscore daily cap reached (%d): not checked", daily_cap())
        raise WalkScoreError("Walk Score daily cap reached")

    owns = client is None
    if owns:
        client = httpx.AsyncClient(timeout=httpx.Timeout(10.0))
    try:
        resp = await client.get(
            WALKSCORE_API_URL,
            params={
                "format": "json",
                "address": address,
                "lat": str(lat),
                "lon": str(lon),
                "transit": "1",
                "bike": "1",
                "wsapikey": api_key,
            },
        )
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:
        # Type only: httpx's message carries the request URL, and the URL carries the API key.
        raise WalkScoreError(f"Walk Score request failed ({type(exc).__name__})") from None
    finally:
        if owns:
            await client.aclose()

    status = data.get("status") if isinstance(data, dict) else None
    if status != 1:
        # 2 = still calculating, 40 = bad key, 41 = quota, 30/31 = bad point / their error (API docs)
        raise WalkScoreError(f"Walk Score returned status {status}")

    transit_obj = data.get("transit") or {}
    bike_obj = data.get("bike") or {}

    result = WalkScoreSummary(
        walk_score=data.get("walkscore"),
        walk_description=data.get("description"),
        transit_score=transit_obj.get("score"),
        transit_description=transit_obj.get("description"),
        bike_score=bike_obj.get("score"),
        bike_description=bike_obj.get("description"),
        ws_link=data.get("ws_link"),
    )
    return result
