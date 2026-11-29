import asyncio
import contextvars
import logging
from typing import Any

import httpx

from backend.config import get_settings
from backend.timing import span


log = logging.getLogger(__name__)

_DEFAULT_TIMEOUT = httpx.Timeout(connect=5.0, read=20.0, write=10.0, pool=5.0)
_MAX_RETRIES = 3
_BACKOFF_BASE = 0.5

_shared_client: httpx.AsyncClient | None = None

# Set for the length of an MCP tool call: every Socrata request it makes (City and County) carries the MCP app
# token instead of the site's (PRD §9). Unset (the site's own requests) = no change.
MCP_APP_TOKEN: contextvars.ContextVar[str | None] = contextvars.ContextVar("mcp_socrata_app_token", default=None)


class SocrataError(RuntimeError):
    pass


class SocrataClientError(SocrataError):
    """Non-retryable client error (4xx) from the Socrata API."""

    def __init__(self, message: str, status_code: int):
        super().__init__(message)
        self.status_code = status_code


def get_shared_client() -> httpx.AsyncClient:
    global _shared_client
    if _shared_client is None or _shared_client.is_closed:
        _shared_client = httpx.AsyncClient(
            timeout=_DEFAULT_TIMEOUT,
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
            http2=True,
        )
    return _shared_client


async def close_shared_client() -> None:
    global _shared_client
    if _shared_client is not None and not _shared_client.is_closed:
        await _shared_client.aclose()
        _shared_client = None


async def socrata_get(
    dataset_id: str,
    params: dict[str, Any],
    *,
    client: httpx.AsyncClient | None = None,
    base_url: str | None = None,
    app_token: str | None = None,
) -> list[dict[str, Any]]:
    """One Socrata query, with retry/backoff. The call's outcome (not each attempt) is counted for the
    live failure rate (data_health/live.py), and ``DATA_HEALTH_FAULT=socrata:<id>`` forces it to fail."""
    from backend.data_health import live

    sid = live.source_for_dataset(dataset_id)
    if live.fault("socrata", dataset_id, sid):
        live.record(sid, False)
        raise SocrataError(f"Socrata request failed for {dataset_id}: forced by DATA_HEALTH_FAULT")
    try:
        out = await _socrata_get(dataset_id, params, client=client, base_url=base_url, app_token=app_token)
    except Exception:
        live.record(sid, False)
        raise
    live.record(sid, True)
    return out


async def _socrata_get(
    dataset_id: str,
    params: dict[str, Any],
    *,
    client: httpx.AsyncClient | None = None,
    base_url: str | None = None,
    app_token: str | None = None,
) -> list[dict[str, Any]]:
    settings = get_settings()
    if "$limit" not in params:
        raise ValueError(f"Socrata query for {dataset_id} missing $limit guard")

    url = f"{base_url or settings.socrata_base}/{dataset_id}.json"
    headers: dict[str, str] = {}
    token = app_token if app_token is not None else settings.socrata_app_token
    # An MCP tool call runs under its own app token (PRD §9; set by backend/connector/server.py).
    override = MCP_APP_TOKEN.get()
    if override:
        token = override
    if token:
        headers["X-App-Token"] = token

    if client is None:
        client = get_shared_client()

    for attempt in range(_MAX_RETRIES):
        try:
            # One span per HTTP attempt (connection-pool wait included), so the Profile's timings can tell a
            # slow dataset from a crowded request (decision Item 81); a pass-through outside a collector.
            with span(f"socrata.{dataset_id}"):
                resp = await client.get(url, params=params, headers=headers)
            if resp.status_code >= 500:
                raise httpx.HTTPStatusError(
                    f"socrata {resp.status_code}", request=resp.request, response=resp
                )
            resp.raise_for_status()
            return resp.json()
        except (httpx.HTTPError, httpx.HTTPStatusError) as exc:
            if isinstance(exc, httpx.HTTPStatusError) and 400 <= exc.response.status_code < 500:
                raise SocrataClientError(
                    f"Socrata client error {exc.response.status_code} for {dataset_id}: {exc}",
                    status_code=exc.response.status_code,
                ) from exc
            if attempt == _MAX_RETRIES - 1:
                raise SocrataError(f"Socrata request failed for {dataset_id}: {exc}") from exc
            wait = _BACKOFF_BASE * (2 ** attempt)
            log.warning("Socrata retry %d for %s after %.1fs: %s", attempt + 1, dataset_id, wait, exc)
            await asyncio.sleep(wait)
    return []


async def grouped_count(
    dataset_id: str,
    *,
    where: str,
    group: str,
    select: str,
    limit: int,
    order: str = "count DESC",
    client: httpx.AsyncClient | None = None,
) -> list[dict[str, Any]]:
    """Run a grouped `count(*) as count` aggregation — the shape every retrieval
    module's "top N by category" query shares."""
    return await socrata_get(
        dataset_id,
        {
            "$where": where,
            "$group": group,
            "$select": f"{select},count(*) as count",
            "$order": order,
            "$limit": limit,
        },
        client=client,
    )


async def socrata_aggregate(
    dataset_id: str,
    *,
    where: str,
    group: str,
    select: str,
    limit: int,
    order: str = "count DESC",
    client: httpx.AsyncClient | None = None,
) -> list[dict[str, Any]]:
    """Run a grouped aggregation with caller-defined $select expressions."""
    return await socrata_get(
        dataset_id,
        {
            "$where": where,
            "$group": group,
            "$select": select,
            "$order": order,
            "$limit": limit,
        },
        client=client,
    )
