"""The site's anti-scrape limits (decision Items 164-167): limits a person browsing never meets and a script does.

- the subject key: ``user:<id>`` signed in, a keyed hash of the /64-bucketed network signed out, never a raw address
- the Profile's distinct lots per Chicago day (100 signed out, 300 signed in, 1,000 Pro, admin exempt): the 100th
  lot passes, the 101st is refused, the same lot again is free, a new Chicago day resets; its own count, apart from
  the Deep analysis / connector 60; internal callers (no request) are never limited
- the burst guards (30 a minute on the resolving routes, 120 on the late parts)
- Discovery: previews 60 a minute + 200 an hour, searches 120 a minute, Pro paging capped at offset 10,000
- the Walk Score daily guard: past the cap the score is "not checked", never asked
No network: resolution and payloads are stubs.
"""

from __future__ import annotations

import sqlite3
from unittest.mock import MagicMock, patch

import httpx
import pytest
import pytest_asyncio
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend import db, lot_opens, main, rate_limit, site_limits
from backend.discovery import api as discovery_api
from backend.discovery import parcel_source
from backend.discovery.parcel import DictParcel, default_source
from backend.retrieval.neighborhood import walkscore

FREE = {"id": "u_free", "email": "f@example.com", "name": "F", "tier": "free"}
PRO = {"id": "u_pro", "email": "p@example.com", "name": "P", "tier": "premium"}
ADMIN = {"id": "u_admin", "email": "a@example.com", "name": "A", "tier": "admin"}
IP = "203.0.113.9"


@pytest_asyncio.fixture
async def store(tmp_path, monkeypatch):
    settings = MagicMock()
    settings.db_path = str(tmp_path / "s.db")
    settings.upload_dir = tmp_path / "uploads"
    settings.report_store_dir = tmp_path / "reports"
    for k in ("SITE_LOTS_ANON_DAY", "SITE_LOTS_FREE_DAY", "SITE_LOTS_PRO_DAY", "WALKSCORE_DAILY_CAP"):
        monkeypatch.delenv(k, raising=False)
    with patch("backend.db.get_settings", return_value=settings):
        await db.init_db()
        yield settings.db_path
        await db.close_db()


def _request(ip: str = IP):
    req = MagicMock()
    req.cookies = {}
    req.headers = {"x-real-ip": ip}
    req.client = MagicMock(host="10.0.0.2")
    return req


def _rl(pin: str | None = "14313250010000", lat: float = 41.91, lon: float = -87.677):
    return main.ResolvedLocation(lat, lon, "1601 N Milwaukee Ave", pin, "authoritative" if pin else "approximate", "x")


def _pin(i: int) -> str:
    return f"{1400000000 + i:010d}0000"


# ── The subject key ───────────────────────────────────────────────────────────────────────────────────────────

class TestSubject:
    def test_signed_in_is_the_account(self):
        assert rate_limit.subject_key(_request(), FREE) == "user:u_free"

    def test_signed_out_is_a_keyed_hash_never_the_address(self):
        key = rate_limit.subject_key(_request(), None)
        assert key.startswith("ip:") and IP not in key and "203.0.113" not in key
        assert key == rate_limit.subject_key(_request(), None)
        assert key != rate_limit.subject_key(_request("198.51.100.7"), None)

    def test_ipv6_is_one_subject_per_64(self):
        a = rate_limit.subject_key(_request("2001:db8:1:2::1"), None)
        assert a == rate_limit.subject_key(_request("2001:db8:1:2:ffff::9"), None)
        assert a != rate_limit.subject_key(_request("2001:db8:1:3::1"), None)

    def test_the_dev_stand_in_counts_by_network(self):
        assert rate_limit.subject_key(_request(), {"id": "dev", "tier": "admin"}).startswith("ip:")

    @pytest.mark.asyncio
    async def test_no_raw_address_is_stored(self, store):
        await site_limits.count_lot(_request(), None, _rl())
        dump = repr(sqlite3.connect(store).execute("SELECT * FROM lot_opens").fetchall())
        assert IP not in dump and "203.0.113" not in dump and "1431325001" not in dump


# ── The Profile: distinct lots a Chicago day ──────────────────────────────────────────────────────────────────

class TestLotsPerDay:
    @pytest.mark.asyncio
    async def test_signed_out_100th_passes_101st_refused_same_lot_free(self, store):
        req = _request()
        for i in range(100):
            await site_limits.count_lot(req, None, _rl(_pin(i)))
        with pytest.raises(HTTPException) as e:
            await site_limits.count_lot(req, None, _rl(_pin(100)))
        assert e.value.status_code == 429
        d = e.value.detail
        assert d["error"] == "lots_per_day" and d["limit"] == 100 and d["signed_in"] is False
        assert d["resets_at"].endswith(("-06:00", "-05:00")) and "T00:00:00" in d["resets_at"]
        # A lot already opened today (or a unit of it: same PIN10) is still free at the limit.
        await site_limits.count_lot(req, None, _rl(_pin(5)))
        await site_limits.count_lot(req, None, _rl(_pin(5)[:10] + "1001"))

    @pytest.mark.asyncio
    async def test_a_new_chicago_day_resets(self, store, monkeypatch):
        monkeypatch.setenv("SITE_LOTS_ANON_DAY", "2")
        monkeypatch.setattr(lot_opens, "today", lambda: "2026-12-10")
        req = _request()
        await site_limits.count_lot(req, None, _rl(_pin(1)))
        await site_limits.count_lot(req, None, _rl(_pin(2)))
        with pytest.raises(HTTPException):
            await site_limits.count_lot(req, None, _rl(_pin(3)))
        monkeypatch.setattr(lot_opens, "today", lambda: "2026-12-11")
        await site_limits.count_lot(req, None, _rl(_pin(3)))

    @pytest.mark.asyncio
    @pytest.mark.parametrize("user,limit", [(FREE, 300), (PRO, 1000)])
    async def test_each_plan_has_its_limit(self, store, user, limit):
        req = _request()
        for i in range(limit):
            await site_limits.count_lot(req, user, _rl(_pin(i)))
        with pytest.raises(HTTPException) as e:
            await site_limits.count_lot(req, user, _rl(_pin(limit)))
        assert e.value.detail["limit"] == limit and e.value.detail["signed_in"] is True

    @pytest.mark.asyncio
    async def test_admin_is_exempt(self, store, monkeypatch):
        monkeypatch.setenv("SITE_LOTS_PRO_DAY", "1")
        for i in range(5):
            await site_limits.count_lot(_request(), ADMIN, _rl(_pin(i)))
        assert await lot_opens.site_opened_today("user:u_admin") == 0

    @pytest.mark.asyncio
    async def test_limits_come_from_the_environment(self, store, monkeypatch):
        monkeypatch.setenv("SITE_LOTS_FREE_DAY", "1")
        await site_limits.count_lot(_request(), FREE, _rl(_pin(1)))
        with pytest.raises(HTTPException):
            await site_limits.count_lot(_request(), FREE, _rl(_pin(2)))

    @pytest.mark.asyncio
    async def test_a_withheld_pin_counts_by_the_rounded_point(self, store, monkeypatch):
        monkeypatch.setenv("SITE_LOTS_ANON_DAY", "1")
        req = _request()
        await site_limits.count_lot(req, None, _rl(None, 41.910012, -87.677013))
        await site_limits.count_lot(req, None, _rl(None, 41.910034, -87.676981))  # the same ~11 m point
        with pytest.raises(HTTPException):
            await site_limits.count_lot(req, None, _rl(None, 41.9200, -87.6770))

    @pytest.mark.asyncio
    async def test_networks_and_accounts_count_apart(self, store, monkeypatch):
        monkeypatch.setenv("SITE_LOTS_ANON_DAY", "1")
        await site_limits.count_lot(_request(), None, _rl(_pin(1)))
        await site_limits.count_lot(_request("198.51.100.7"), None, _rl(_pin(2)))
        await site_limits.count_lot(_request(), FREE, _rl(_pin(3)))  # signing in counts the account instead

    @pytest.mark.asyncio
    async def test_its_own_count_apart_from_the_deep_analysis_60(self, store):
        for i in range(lot_opens.LOTS_PER_DAY):
            assert await lot_opens.open_lot("u_free", _pin(i))
        assert not await lot_opens.open_lot("u_free", _pin(999))
        await site_limits.count_lot(_request(), FREE, _rl(_pin(999)))  # the site counter is untouched
        assert await lot_opens.opened_today("u_free") == lot_opens.LOTS_PER_DAY
        assert await lot_opens.site_opened_today("user:u_free") == 1

    @pytest.mark.asyncio
    async def test_account_deletion_drops_its_site_rows(self, store):
        conn = db._get_db()
        await conn.execute("INSERT INTO users (id, email, name, tier, created_at, updated_at) VALUES ('u9', "
                           "'a@x.test', 'A', 'free', 0, 0)")
        await conn.commit()
        await site_limits.count_lot(_request(), {"id": "u9", "tier": "free"}, _rl(_pin(1)))
        assert await lot_opens.site_opened_today("user:u9") == 1
        await db.delete_user_account("u9")
        assert await lot_opens.site_opened_today("user:u9") == 0

    @pytest.mark.asyncio
    async def test_internal_callers_are_never_limited(self, store, monkeypatch):
        monkeypatch.setenv("SITE_LOTS_ANON_DAY", "0")
        await site_limits.count_lot(None, None, _rl(_pin(1)))
        assert await main._resolve_counted(None, "1601 N Milwaukee Ave", None, None, None) is None

    def test_the_payload_itself_holds_no_limit(self):
        import inspect

        for fn in (main._scorecard_payload, main._finish_scorecard_payload, main._fetch_scorecard_data):
            src = inspect.getsource(fn)
            assert "site_limits" not in src and "_resolve_counted" not in src


# ── The routes ────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def routes(monkeypatch):
    """The three resolving routes with resolution and payloads stubbed; each address is its own lot."""
    async def resolve(address, lat, lon, pin, **_kw):
        n = int("".join(ch for ch in address if ch.isdigit()) or 0)
        return _rl(_pin(n))

    async def first(address, lat, lon, pin, *, rl=None):
        return {"resolved_pin": rl.pin if rl else None}

    async def payload(address, lat, lon, pin, *, walkscore=True, rl=None):
        return {"resolved_pin": rl.pin if rl else None}

    async def overview(address, lat, lon, pin, request=None, *, resolve=None):
        rl = await resolve() if resolve else None
        return {"resolved_pin": rl.pin if rl else None}

    monkeypatch.setattr(main, "_resolve_location", resolve)
    monkeypatch.setattr(main, "_scorecard_first_payload", first)
    monkeypatch.setattr(main, "_scorecard_payload", payload)
    from backend import profile_parts

    monkeypatch.setattr(profile_parts, "overview", overview)
    who = {"user": None}

    async def current_user(_request):
        return who["user"]

    monkeypatch.setattr(rate_limit, "get_current_user", current_user)
    return who


class TestRoutes:
    def test_a_page_view_counts_one_lot_and_the_limit_answers_429(self, store, routes, monkeypatch):
        monkeypatch.setenv("SITE_LOTS_ANON_DAY", "2")
        c = TestClient(main.app)
        for path in ("/api/scorecard/first", "/api/profile/overview", "/api/scorecard"):
            assert c.get(path, params={"address": "1 Lot St"}).json()["resolved_pin"] == _pin(1)
        assert c.get("/api/profile/overview", params={"address": "2 Lot St"}).status_code == 200
        r = c.get("/api/profile/overview", params={"address": "3 Lot St"})
        assert r.status_code == 429 and r.json()["detail"]["error"] == "lots_per_day"
        assert r.json()["detail"]["signed_in"] is False
        assert c.get("/api/scorecard/first", params={"address": "3 Lot St"}).status_code == 429
        assert c.get("/api/scorecard", params={"address": "1 Lot St"}).status_code == 200  # same lot: free

    def test_burst_guard_30_a_minute_on_the_resolving_routes(self, store, routes):
        routes["user"] = FREE
        c = TestClient(main.app)
        for _ in range(30):
            assert c.get("/api/scorecard/first", params={"address": "1 Lot St"}).status_code == 200
        r = c.get("/api/profile/overview", params={"address": "1 Lot St"})
        assert r.status_code == 429 and r.json()["detail"]["error"] == "too_many_requests"
        assert int(r.headers["Retry-After"]) > 0

    def test_admin_skips_the_burst_guard(self, store, routes):
        routes["user"] = ADMIN
        c = TestClient(main.app)
        for _ in range(35):
            assert c.get("/api/scorecard/first", params={"address": "1 Lot St"}).status_code == 200

    def test_burst_guard_120_a_minute_on_the_parts(self, store, routes, monkeypatch):
        from backend import profile_parts

        async def part(name, lookup, have, request=None):
            return {"part": name}

        monkeypatch.setattr(profile_parts, "part", part)
        c = TestClient(main.app)
        for _ in range(120):
            assert c.get("/api/profile/part/history", params={"lookup": "x"}).status_code == 200
        assert c.get("/api/profile/part/money", params={"lookup": "x"}).status_code == 429

    def test_an_address_outside_chicago_counts_nothing(self, store, routes, monkeypatch):
        async def elsewhere(*_a, **_k):
            return main.ResolvedLocation(38.9, -77.03, "1600 Pennsylvania Ave", None, "approximate", "x")

        monkeypatch.setattr(main, "_resolve_location", elsewhere)
        r = TestClient(main.app).get("/api/scorecard/first", params={"address": "1600 Pennsylvania Ave"})
        assert r.status_code == 422
        assert sqlite3.connect(store).execute("SELECT COUNT(*) FROM lot_opens").fetchone()[0] == 0


# ── Discovery ─────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def discovery():
    parcel_source.set_snapshot("limits-v1", [
        DictParcel(f"p{i}", {"land_use_class": "residential", "land_sqft": 1000 + i}) for i in range(30)
    ])
    yield TestClient(main.app)
    parcel_source._current_version = None
    default_source.clear()


SEARCH = {"userFilters": {}, "sort": {"key": "lot_size", "dir": "asc"}}


class TestDiscovery:
    def test_previews_60_a_minute(self, discovery):
        for _ in range(60):
            assert discovery.get("/api/discovery/parcel", params={"pin": "p1"}).status_code == 200
        r = discovery.get("/api/discovery/parcel", params={"pin": "p2"})
        assert r.status_code == 429
        assert r.json()["detail"]["error"] == "too_many_previews"
        assert 0 < r.json()["detail"]["retry_after_s"] <= 61 and r.headers["Retry-After"]

    def test_previews_200_an_hour(self, discovery, monkeypatch):
        clock = {"t": 1_000_000.0}
        monkeypatch.setattr(rate_limit.time, "time", lambda: clock["t"])
        for i in range(200):
            clock["t"] += 2  # 30 a minute: under the minute window
            assert discovery.get("/api/discovery/parcel", params={"pin": "p1"}).status_code == 200, i
        clock["t"] += 2
        r = discovery.get("/api/discovery/parcel", params={"pin": "p1"})
        assert r.status_code == 429 and r.json()["detail"]["retry_after_s"] > 60
        clock["t"] += 3600
        assert discovery.get("/api/discovery/parcel", params={"pin": "p1"}).status_code == 200

    def test_searches_120_a_minute_shared_by_search_and_pins(self, discovery):
        for i in range(120):
            path = "/api/discovery/search" if i % 2 else "/api/discovery/search/pins"
            assert discovery.post(path, json=SEARCH).status_code == 200
        r = discovery.post("/api/discovery/search", json=SEARCH)
        assert r.status_code == 429 and r.json()["detail"]["error"] == "too_many_searches"

    def test_free_search_is_unchanged_and_pins_keep_upside(self, discovery):
        main.app.dependency_overrides[discovery_api.get_current_user] = lambda: None
        try:
            body = discovery.post("/api/discovery/search",
                                  json={**SEARCH, "includePins": True, "includeMatchIds": True}).json()
        finally:
            main.app.dependency_overrides.clear()
        assert body["result"]["gated"] is True and len(body["result"]["rows"]) == discovery_api.FREE_ROW_CAP
        assert body["result"]["total"] == 30 and "upside" in body["pins"]["points"][0]
        assert len(body["matchIds"]) <= 30

    def test_pro_offset_capped_at_10000(self, discovery):
        main.app.dependency_overrides[discovery_api.get_current_user] = lambda: PRO
        try:
            ok = discovery.post("/api/discovery/search", json={**SEARCH, "offset": 10_000, "limit": 10})
            assert ok.status_code == 200
            r = discovery.post("/api/discovery/search", json={**SEARCH, "offset": 10_001, "limit": 10})
            assert r.status_code == 400 and r.json()["detail"]["error"] == "offset_too_large"
            assert discovery.post("/api/discovery/search", json={**SEARCH, "offset": 0, "limit": 10}).json()["result"]["nextOffset"] == 10
        finally:
            main.app.dependency_overrides.clear()

    def test_the_last_page_before_the_cap_has_no_next(self, monkeypatch):
        parcel_source.set_snapshot("limits-v2", [
            DictParcel(f"q{i}", {"land_use_class": "residential", "land_sqft": 1000 + i}) for i in range(60)
        ])
        monkeypatch.setattr(discovery_api, "MAX_OFFSET", 20)
        main.app.dependency_overrides[discovery_api.get_current_user] = lambda: PRO
        try:
            c = TestClient(main.app)
            page = c.post("/api/discovery/search", json={**SEARCH, "offset": 10, "limit": 10}).json()["result"]
            assert page["nextOffset"] == 20
            page = c.post("/api/discovery/search", json={**SEARCH, "offset": 20, "limit": 10}).json()["result"]
            assert page["nextOffset"] is None
        finally:
            main.app.dependency_overrides.clear()
            parcel_source._current_version = None
            default_source.clear()

    def test_admin_is_exempt(self, discovery, monkeypatch):
        async def admin(_request):
            return ADMIN

        monkeypatch.setattr(rate_limit, "get_current_user", admin)
        for _ in range(70):
            assert discovery.get("/api/discovery/parcel", params={"pin": "p1"}).status_code == 200


# ── Walk Score's daily guard ──────────────────────────────────────────────────────────────────────────────────

def _ws_ok(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"status": 1, "walkscore": 90, "description": "Walker's Paradise",
                                     "transit": {"score": 70}, "bike": {"score": 80}})


class TestWalkScoreGuard:
    @pytest.mark.asyncio
    async def test_past_the_cap_it_is_not_checked_and_never_asked(self, store, monkeypatch):
        monkeypatch.setenv("WALKSCORE_DAILY_CAP", "2")
        monkeypatch.setattr(walkscore.get_settings(), "walkscore_api_key", "k")
        calls = []

        def handler(request):
            calls.append(request)
            return _ws_ok(request)

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        for _ in range(2):
            assert (await walkscore.fetch_walkscore(41.9, -87.6, "x", client=client)).walk_score == 90
        with pytest.raises(walkscore.WalkScoreError):
            await walkscore.fetch_walkscore(41.9, -87.6, "x", client=client)
        assert len(calls) == 2
        row = sqlite3.connect(store).execute("SELECT subject, used FROM usage_counters").fetchall()
        assert row == [(walkscore.GUARD_SUBJECT, 2)]

    @pytest.mark.asyncio
    async def test_the_count_is_per_chicago_day(self, store, monkeypatch):
        from backend import quotas

        monkeypatch.setenv("WALKSCORE_DAILY_CAP", "1")
        monkeypatch.setattr(walkscore.get_settings(), "walkscore_api_key", "k")
        client = httpx.AsyncClient(transport=httpx.MockTransport(_ws_ok))
        monkeypatch.setattr(quotas, "day_period", lambda now=None: "2026-12-10")
        await walkscore.fetch_walkscore(41.9, -87.6, "x", client=client)
        with pytest.raises(walkscore.WalkScoreError):
            await walkscore.fetch_walkscore(41.9, -87.6, "x", client=client)
        monkeypatch.setattr(quotas, "day_period", lambda now=None: "2026-12-11")
        assert (await walkscore.fetch_walkscore(41.9, -87.6, "x", client=client)).walk_score == 90

    @pytest.mark.asyncio
    async def test_no_database_means_no_counting(self, monkeypatch):
        monkeypatch.setenv("WALKSCORE_DAILY_CAP", "0")
        monkeypatch.setattr(walkscore.get_settings(), "walkscore_api_key", "k")
        client = httpx.AsyncClient(transport=httpx.MockTransport(_ws_ok))
        assert (await walkscore.fetch_walkscore(41.9, -87.6, "x", client=client)).walk_score == 90

    @pytest.mark.asyncio
    async def test_the_neighborhood_orchestrator_reports_it_unchecked(self, store, monkeypatch):
        """Item 65: a capped Walk Score is a failed source ("not checked"), never a missing or zero score."""
        monkeypatch.setenv("WALKSCORE_DAILY_CAP", "0")
        monkeypatch.setattr(walkscore.get_settings(), "walkscore_api_key", "k")
        with pytest.raises(walkscore.WalkScoreError, match="cap"):
            await walkscore.fetch_walkscore(41.9, -87.6, "x")
