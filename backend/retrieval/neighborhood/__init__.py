"""Neighborhood domain orchestrator.

Fetches community area demographics, census tract demographics,
transit proximity data, and Walk Score for a given location.
"""

import asyncio
import logging

import httpx

from backend.timing import timed
from backend.config import get_settings
from backend.models import (
    CensusTractDemographics,
    DivvyAccess,
    NeighborhoodSummary,
    RentEvidence,
    WalkScoreSummary,
    WardInfo,
)
from backend.data_health.failures import NEIGHBORHOOD_GAPS
from backend.retrieval.geo import resolve_census_tract
from backend.retrieval.neighborhood.census_tract import fetch_census_tract
from backend.retrieval.neighborhood.demographics import fetch_demographics
from backend.retrieval.neighborhood.rent import rent_evidence
from backend.retrieval.neighborhood.wards import ward_by_point
from backend.retrieval.neighborhood.transit import (
    build_transit_access,
    check_tod_eligibility,
    find_nearest_stations,
)
from backend.retrieval.neighborhood.walkscore import fetch_walkscore

log = logging.getLogger(__name__)


async def walkscore_summary(
    lat: float, lon: float, address: str | None, *, client: httpx.AsyncClient | None = None,
) -> NeighborhoodSummary:
    """The neighborhood summary with only Walk Score in it: the Profile's Overview tile (decision Item 89).
    Walk Score may not be cached (its terms), so the Neighborhood part runs ``neighborhood_domain`` with
    ``include_walkscore=False`` and keeps this answer; a failure is the same ``data_gaps`` label."""
    summary = NeighborhoodSummary()
    has_coords = lat != 0.0 or lon != 0.0
    if not (has_coords and address and get_settings().walkscore_api_key):
        return summary
    try:
        summary.walkscore = await timed("neighborhood.walkscore", fetch_walkscore(lat, lon, address, client=client))
    except Exception as exc:  # noqa: BLE001 - named as the domain names it
        log.warning("Neighborhood walkscore failed: %s", exc)
        summary.data_gaps = [label for k, label in NEIGHBORHOOD_GAPS.items() if k == "walkscore"]
    return summary


async def neighborhood_domain(
    lat: float,
    lon: float,
    *,
    community_area: int | None = None,
    address: str | None = None,
    workflow: str = "general",
    client: httpx.AsyncClient | None = None,
    include_walkscore: bool = True,
) -> NeighborhoodSummary:
    """Fetch demographics, transit, and Walk Score data for a location. ``include_walkscore=False`` skips
    Walk Score for a caller that already holds this view's answer (it can't be cached)."""
    owns = client is None
    if owns:
        client = httpx.AsyncClient(timeout=httpx.Timeout(15.0))
    try:
        tasks: dict[str, asyncio.Task] = {}

        skip_demographics = workflow in ("property_intelligence",)
        if community_area is not None and not skip_demographics:
            tasks["demographics"] = asyncio.create_task(timed(
                "neighborhood.demographics", fetch_demographics(community_area, client=client),
            ))

        has_coords = lat != 0.0 or lon != 0.0
        if has_coords:
            tasks["stations"] = asyncio.create_task(timed(
                "neighborhood.stations", find_nearest_stations(lat, lon),
            ))
            tasks["tod"] = asyncio.create_task(timed(
                "neighborhood.tod", check_tod_eligibility(lat, lon, client=client),
            ))
            tasks["census_tract"] = asyncio.create_task(timed(
                "neighborhood.census_tract", _fetch_census_tract(lat, lon, client=client),
            ))
            from backend.retrieval.neighborhood.traffic import get_traffic_context
            tasks["traffic"] = asyncio.create_task(timed(
                "neighborhood.traffic", get_traffic_context(lat, lon, client=client),
            ))
            from backend.retrieval.neighborhood.divvy import find_nearest_divvy
            tasks["divvy"] = asyncio.create_task(timed(
                "neighborhood.divvy", find_nearest_divvy(lat, lon, client=client),
            ))

        if has_coords and address and include_walkscore:
            settings = get_settings()
            if settings.walkscore_api_key:
                tasks["walkscore"] = asyncio.create_task(timed(
                    "neighborhood.walkscore", fetch_walkscore(lat, lon, address, client=client),
                ))

        results: dict[str, object] = {}
        failed: list[str] = []
        if tasks:
            done = await asyncio.gather(*tasks.values(), return_exceptions=True)
            for key, value in zip(tasks.keys(), done):
                if isinstance(value, Exception):
                    log.warning("Neighborhood %s failed: %s", key, value)
                    results[key] = None
                    failed.append(key)
                else:
                    results[key] = value

        # Ward + alderman: in-memory point-in-polygon over the preloaded ward
        # layer — the political unit for any rezoning/variance conversation.
        ward_info = ward_by_point(lat, lon) if has_coords else None

        # Official rent (WS4 PR2) needs the tract's own bedroom cells to decide whether the PUMA's are
        # wanted, so it runs after the tract request; its failures are named, never hidden.
        rent = None
        census_tract = results.get("census_tract")
        if community_area is not None or census_tract is not None:
            try:
                rent = await rent_evidence(community_area, census_tract, client=client)
            except Exception as exc:  # noqa: BLE001 — rent must never take the rest of the area down
                log.warning("Neighborhood rent failed: %s", exc)
                failed.append("rent")

        summary = _build_summary(
            results.get("demographics"),
            results.get("census_tract"),
            results.get("stations"),
            results.get("tod"),
            results.get("walkscore"),
            ward_info,
            results.get("traffic"),
            results.get("divvy"),
            rent,
        )
        summary.data_gaps = [label for k, label in NEIGHBORHOOD_GAPS.items() if k in failed]
        return summary
    finally:
        if owns:
            await client.aclose()


async def _fetch_census_tract(
    lat: float,
    lon: float,
    *,
    client: httpx.AsyncClient,
) -> CensusTractDemographics | None:
    tract_fips = await resolve_census_tract(lat, lon, client=client)
    if not tract_fips:
        return None
    return await fetch_census_tract(tract_fips, client=client)


def _build_summary(
    demographics,
    census_tract: CensusTractDemographics | None = None,
    station_result: dict | None = None,
    tod_result: dict | None = None,
    walkscore_result: WalkScoreSummary | None = None,
    ward_info: dict | None = None,
    traffic_result: dict | None = None,
    divvy_result: DivvyAccess | None = None,
    rent: RentEvidence | None = None,
) -> NeighborhoodSummary:
    from backend.models import TrafficSummary

    transit = build_transit_access(station_result, tod_result)
    ward = WardInfo(**ward_info) if ward_info else None
    traffic = TrafficSummary(**traffic_result) if traffic_result else None
    return NeighborhoodSummary(
        demographics=demographics,
        census_tract=census_tract,
        transit=transit,
        walkscore=walkscore_result,
        ward=ward,
        traffic=traffic,
        divvy=divvy_result,
        rent=rent,
    )
