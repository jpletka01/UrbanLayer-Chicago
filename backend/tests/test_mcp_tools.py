# ruff: noqa: F811 — the shared MCP fixtures are imported from test_mcp_connector and used by name
"""The MCP connector's MVP tools and limits (PRD §5, §6, §8, §9, §11 "MVP"; decision Items 149-153).

``screen_parcels``, ``get_parcel_profile``, ``search_code`` and ``get_code_section`` through the real /mcp stack
(token, SDK, our ``_run_tool``), plus the limits driven directly where calls must overlap. Every source is mocked:
the Profile payload is built from the recorded 1601 N Milwaukee provenance, Qdrant is an httpx MockTransport that
refuses, and no model, Walk Score or Socrata request is made.
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend import db, lot_opens
from backend.connector import limits, profile, server, store
from backend.connector.envelope import MAX_CHARS
from backend.models import CodeChunk
from backend.tests.test_mcp_connector import (  # noqa: F401 — fixtures are used by name
    ORIGIN,
    _structured,
    app,
    call_tool,
    client,
    mcp_settings,
    resolution,
    store_db,
    tokens,
)

PIN = "14313320180000"
REPO = Path(__file__).resolve().parents[2]
PROVENANCE = json.loads((REPO / "backend/tests/fixtures/profile_provenance_1601_milwaukee.json").read_text())["provenance"]


@pytest.fixture(autouse=True)
def _fresh_limits():
    limits.reset()
    yield
    limits.reset()


def _payload(pin: str = PIN, **over) -> dict:
    data = {
        "resolved_pin": pin, "resolved_confidence": "authoritative", "nearest_parcel_unverified": False,
        "provenance": dict(PROVENANCE), "partial_failures": [],
        "context": {
            "resolved_address": "1601 N Milwaukee Ave",
            "coverage_notes": [
                {"id": "historic_district", "applies": "parcel", "section": "2-120-740", "link": None, "params": {},
                 "text": "This parcel is in the Milwaukee Avenue landmark district; exterior changes need review."},
                {"id": "aldermanic", "applies": "all", "text": "Every parcel: the alderman's role.", "params": {}},
            ],
            "unit_yield": {"units": 11, "base_units": 11, "lot_sqft": 11951, "min_lot_area_per_unit": 1000,
                           "arithmetic": "11,951 sq ft ÷ 1,000 sq ft per unit = 12.0 → 11 units",
                           "caveat": "Lot area per unit only; other standards can bind first."},
            "code_currency": {"current_through": "2026-06-17", "since": {"title17": 10, "cited_other": 0}},
            "property": {"nominal_assessment": False},
        },
    }
    data.update(over)
    return data


@pytest.fixture
def scorecard(monkeypatch):
    """Patch the Profile's full path; ``seen`` records each build's Socrata token and Walk Score switch."""
    from backend import main
    from backend.retrieval.socrata import MCP_APP_TOKEN

    seen = {"calls": 0, "delay": 0.0, "walkscore": [], "token": [], "raise": None}

    async def fake(address, lat, lon, pin, *, walkscore=True):
        seen["calls"] += 1
        seen["walkscore"].append(walkscore)
        seen["token"].append(MCP_APP_TOKEN.get())
        if seen["delay"]:
            await asyncio.sleep(seen["delay"])
        if seen["raise"]:
            raise seen["raise"]
        return _payload(pin)

    monkeypatch.setattr(main, "_scorecard_payload", fake)
    return seen


def _rows(sql: str, *args) -> list[dict]:
    async def _q():
        cur = await db._get_db().execute(sql, args)
        return [dict(r) for r in await cur.fetchall()]
    return asyncio.run(_q())


def _result(resp) -> dict:
    assert resp.status_code == 200, resp.text
    return resp.json()["result"]


def _size(result: dict) -> int:
    return len(json.dumps(result.get("structuredContent") or {}, ensure_ascii=False, separators=(",", ":"))) + sum(
        len(c.get("text", "")) for c in result.get("content") or [])


# --- get_parcel_profile --------------------------------------------------------------------------------------


class TestProfile:
    def test_default_sections_envelope(self, client, scorecard):
        t = tokens(client)
        r = _result(call_tool(client, t["access_token"], "get_parcel_profile", {"pin": PIN}))
        env = r["structuredContent"]
        assert env["status"] == "ok" and env["identity"]["pin"] == PIN
        assert env["sections"] == ["zoning", "lot", "overlays"]
        facts = {f["id"]: f for f in env["facts"]}
        assert facts["zoning.district"] == {**facts["zoning.district"], "kind": "record", "value": "B3-2"}
        assert facts["zoning.far"]["kind"] == "code_rule" and facts["zoning.far"]["section"] == "17-3-0403-A"
        uy = facts["zoning.unit_yield"]
        assert uy["kind"] == "calculation" and uy["value"] == 11
        assert uy["arithmetic"] == "11,951 sq ft ÷ 1,000 sq ft per unit = 11.95 → 11"
        assert "other standards" in uy["caveat"]
        assert facts["zoning.setbacks"]["kind"] == "unknown" and facts["section.taxes"]["kind"] == "unknown"
        assert "property.tax_estimate" not in facts and "area.tract.population" not in facts
        assert env["code_current_through"] == {"date": "2026-06-17", "title17_amendments_since": 10}
        assert any(w["code"] == "note.historic_district" for w in env["warnings"])
        assert not any(w["code"] == "note.aldermanic" for w in env["warnings"])
        assert env["view_on_urbanlayer"] == f"{ORIGIN}/scorecard?pin={PIN}&utm_source=mcp"
        assert all(s["url"].startswith("https://") for s in env["sources"])
        assert any(s.get("section") == "17-3-0403-A" for s in env["sources"])
        assert env["disclaimer"].startswith("A screening analysis, not a zoning determination")

    def test_withheld_and_low_confidence(self, client, scorecard):
        t = tokens(client)
        env = _structured(call_tool(client, t["access_token"], "get_parcel_profile",
                                    {"pin": PIN, "sections": ["comps", "area"]}))
        facts = {f["id"]: f for f in env["facts"]}
        withheld = facts["property.comps.median_price"]
        assert withheld["kind"] == "unknown" and "value" not in withheld and "withheld" in withheld["reason"]
        assert "low confidence" in facts["area.tract.vacancy_rate"]["caveat"].lower()
        codes = {w["code"] for w in env["warnings"]}
        assert {"withheld", "low_confidence"} <= codes

    def test_refuses_an_address(self, client, scorecard):
        t = tokens(client)
        r = _result(call_tool(client, t["access_token"], "get_parcel_profile", {"pin": "1601 N Milwaukee Ave"}))
        assert r["isError"] is True and "find_parcel" in r["content"][0]["text"]
        assert scorecard["calls"] == 0

    def test_unknown_section_refused(self, client, scorecard):
        t = tokens(client)
        r = _result(call_tool(client, t["access_token"], "get_parcel_profile", {"pin": PIN, "sections": ["walkscore"]}))
        assert r["isError"] is True and scorecard["calls"] == 0

    def test_not_found(self, client, scorecard):
        scorecard["raise"] = HTTPException(status_code=404, detail="PIN not found")
        t = tokens(client)
        env = _structured(call_tool(client, t["access_token"], "get_parcel_profile", {"pin": PIN}))
        assert env["status"] == "not_found"

    def test_cold_then_warm_units(self, client, scorecard):
        t = tokens(client)
        _structured(call_tool(client, t["access_token"], "get_parcel_profile", {"pin": PIN}))
        _structured(call_tool(client, t["access_token"], "get_parcel_profile", {"pin": PIN, "sections": ["taxes"]}))
        assert scorecard["calls"] == 1
        assert [r["units"] for r in _rows("SELECT units FROM mcp_calls ORDER BY id")] == [5, 1]

    def test_cold_build_past_deadline_returns_building_then_cached(self, client, scorecard, monkeypatch):
        """PRD §11: a cold get_parcel_profile returns within 45 s, in full or as building. The deadline is 40 s;
        here it is shrunk, and the build (kept running by inflight) fills the cache for the retry."""
        assert profile.DEADLINE_S <= 40 < 45
        monkeypatch.setattr(profile, "DEADLINE_S", 0.2)
        scorecard["delay"] = 0.6
        t = tokens(client)
        started = time.monotonic()
        env = _structured(call_tool(client, t["access_token"], "get_parcel_profile", {"pin": PIN}))
        assert time.monotonic() - started < 0.55
        assert env["status"] == "building" and env["retry_after_s"] == profile.RETRY_AFTER_S
        assert env["identity"]["pin"] == PIN and not [f for f in env["facts"] if f["kind"] != "unknown"]
        time.sleep(0.8)
        env = _structured(call_tool(client, t["access_token"], "get_parcel_profile", {"pin": PIN}))
        assert env["status"] == "ok" and scorecard["calls"] == 1
        assert [(r["status"], r["units"]) for r in _rows("SELECT status, units FROM mcp_calls ORDER BY id")] == [
            ("building", 5), ("ok", 1)]

    def test_no_walk_score_and_mcp_socrata_token(self, client, scorecard, monkeypatch):
        from backend.retrieval.neighborhood import walkscore

        hits = []
        for name in [n for n in dir(walkscore) if n.startswith(("get_", "fetch", "walkscore"))]:
            if callable(getattr(walkscore, name)):
                monkeypatch.setattr(walkscore, name, lambda *a, _n=name, **k: hits.append(_n))
        t = tokens(client)
        env = _structured(call_tool(client, t["access_token"], "get_parcel_profile", {"pin": PIN, "sections": list(
            profile.SECTIONS)}))
        assert scorecard["walkscore"] == [False] and scorecard["token"] == ["mcp-token"] and hits == []
        assert "walkscore" not in json.dumps(env).lower()

    def test_profile_path_skips_walk_score_request(self, monkeypatch):
        """``walkscore=False`` reaches the neighborhood domain as ``include_walkscore=False``."""
        from backend import main

        seen = {}

        async def fake_nb(*a, **kw):
            seen.update(kw)
            return None
        monkeypatch.setattr(main, "neighborhood_domain", fake_nb)

        async def go():
            await main._scorecard_task("neighborhood", 41.9, -87.67, "x", pin=None, ca=24, ca_name="West Town",
                                       walkscore=False)
        asyncio.run(go())
        assert seen["include_walkscore"] is False

    def test_full_path_threads_the_switch(self, monkeypatch):
        from backend import main

        seen = []

        def fake_task(key, *a, walkscore=True, **kw):
            seen.append((key, walkscore))
            return asyncio.sleep(0, result=None)
        monkeypatch.setattr(main, "_scorecard_task", fake_task)
        monkeypatch.setattr(main, "_scorecard_data_from", lambda *a, **k: (_ for _ in ()).throw(StopAsyncIteration))
        with pytest.raises(StopAsyncIteration):
            asyncio.run(main._fetch_scorecard_data(41.9, -87.67, "x", pin=PIN, walkscore=False))
        assert seen and all(w is False for _, w in seen)


# --- screen_parcels ------------------------------------------------------------------------------------------


@pytest.fixture
def first_screen(monkeypatch, resolution):
    from backend.retrieval import property as prop
    from backend.retrieval import zoning

    async def fake_zoning(lat, lon, **kw):
        return {"zone_class": "B3-2"}

    async def fake_lot(pin, **kw):
        return {"pin14": pin, "land_sqft": 11951, "land_sqft_source": "geometry", "parcel_geometry": None,
                "shared_outline_with": 0}

    monkeypatch.setattr(zoning, "lookup_zoning", fake_zoning)
    monkeypatch.setattr(prop, "first_lot_facts", fake_lot)
    return resolution


class TestScreen:
    def test_rows(self, client, first_screen):
        t = tokens(client)
        r = _result(call_tool(client, t["access_token"], "screen_parcels",
                              {"addresses": ["1601 N Milwaukee Ave", "1603 N Milwaukee Ave"]}))
        env = r["structuredContent"]
        assert len(env["rows"]) == 2 and env["rows"][0]["index"] == 0
        row = env["rows"][0]
        assert row["identity"]["status"] == "multiple" and len(row["identity"]["candidates"]) == 3
        facts = {f["id"]: f for f in row["facts"]}
        assert facts["zoning.district"]["value"] == "B3-2"
        assert facts["zoning.far"] == {**facts["zoning.far"], "kind": "code_rule", "section": "17-3-0403-A"}
        assert facts["property.land_sqft"]["value"] == 11951 and f"PIN {PIN} only" in facts["property.land_sqft"]["caveat"]
        assert facts["zoning.unit_yield"]["arithmetic"].endswith("= 11.95 → 11")
        assert any(w["code"] == "multiple_parcels" for w in row["warnings"])
        assert first_screen["token"] == "mcp-token"
        assert [x["units"] for x in _rows("SELECT units FROM mcp_calls")] == [2]

    def test_failed_address_is_its_own_row(self, client, first_screen, monkeypatch):
        from backend import main

        real = main._resolve_location

        async def resolve(address, *a, **k):
            if address.startswith("zzz"):
                raise HTTPException(status_code=422, detail="Could not geocode address.")
            return await real(address, *a, **k)
        monkeypatch.setattr(main, "_resolve_location", resolve)
        t = tokens(client)
        env = _structured(call_tool(client, t["access_token"], "screen_parcels",
                                    {"addresses": ["zzz nowhere", "1601 N Milwaukee Ave"]}))
        assert [r["status"] for r in env["rows"]] == ["not_found", "multiple"] and env["status"] == "partial"

    def test_eleven_addresses_refused(self, client, first_screen):
        t = tokens(client)
        r = _result(call_tool(client, t["access_token"], "screen_parcels", {"addresses": ["1 N State St"] * 11}))
        assert r["isError"] is True and "at most 10" in r["content"][0]["text"]
        assert _rows("SELECT status, units FROM mcp_calls") == [{"status": "bad_input", "units": 0}]

    def test_ten_rows_under_size_cap(self, client, first_screen):
        first_screen["cands"] = [f"1431332{i:03d}0000" for i in range(12)]
        t = tokens(client)
        r = _result(call_tool(client, t["access_token"], "screen_parcels",
                              {"addresses": [f"{1600 + i} N Milwaukee Avenue, Chicago, IL 60647" for i in range(10)]}))
        assert len(r["structuredContent"]["rows"]) == 10
        assert _size(r) < MAX_CHARS, _size(r)
        row = r["structuredContent"]["rows"][0]
        assert 3 <= len(row["identity"]["candidates"]) <= 10 and row["identity"]["pin"] in row["identity"]["candidates"]
        assert any(w["code"] == "candidates_cut" for w in row["warnings"])

    def test_condo_tower_rows_stay_under_size_cap(self, client, first_screen):
        first_screen["cands"] = [f"17031{i:05d}1{i:03d}" for i in range(400)]
        t = tokens(client)
        r = _result(call_tool(client, t["access_token"], "screen_parcels",
                              {"addresses": [f"{100 + i} E Walton Pl" for i in range(10)]}))
        assert _size(r) < MAX_CHARS, _size(r)

    def test_201st_screened_address_refused(self, client, first_screen):
        async def used(n):
            await store.log_call(user_id="dev", client_id="c", tool="screen_parcels", status="ok", ms=1, units=n)
        asyncio.run(used(199))
        t = tokens(client)
        assert "rows" in _structured(call_tool(client, t["access_token"], "screen_parcels", {"addresses": ["1 N State"]}))
        r = _result(call_tool(client, t["access_token"], "screen_parcels", {"addresses": ["2 N State"]}))
        assert r["isError"] is True and "200 addresses a day" in r["content"][0]["text"]
        assert _rows("SELECT error_class FROM mcp_calls ORDER BY id DESC LIMIT 1")[0]["error_class"] == "daily_screened"


# --- search_code / get_code_section --------------------------------------------------------------------------


def _chunk(section: str, text: str = "Text.", **kw) -> CodeChunk:
    return CodeChunk(text=text, source_document="Chicago Municipal Code", section=section,
                     section_title=kw.pop("title", "Title"), score=0.9, **kw)


@pytest.fixture
def qdrant_down(monkeypatch):
    """Qdrant refuses every request; the embedding model is a stand-in (no 500 MB load in a unit test)."""
    from backend.retrieval import vector_search

    def refuse(request):
        raise httpx.ConnectError("connection refused", request=request)

    monkeypatch.setattr(vector_search, "_get_qdrant_client",
                        lambda: httpx.AsyncClient(transport=httpx.MockTransport(refuse)))
    monkeypatch.setattr(vector_search, "_model", lambda: SimpleNamespace(
        encode=lambda *a, **k: SimpleNamespace(tolist=lambda: [0.0] * 768)))


class TestCode:
    def test_search(self, client, monkeypatch):
        from backend.retrieval import vector_search

        hits = [_chunk("17-3-0304", "Ground floor residential is ... " * 200, cross_references=["17-3-0503"]),
                _chunk("14B-5-501"), _chunk("17-3-0403-A")]
        monkeypatch.setattr(vector_search, "semantic_search", AsyncMock(return_value=hits))
        t = tokens(client)
        r = _result(call_tool(client, t["access_token"], "search_code",
                              {"query": "ground floor residential in B3", "title": "17", "limit": 5}))
        env = r["structuredContent"]
        assert env["status"] == "ok" and [c["section"] for c in env["code"]] == ["17-3-0304", "17-3-0403-A"]
        first = env["code"][0]
        assert first["truncated"] is True and first["cross_references"] == ["17-3-0503"]
        assert env["code_current_through"]["date"]
        assert all(s["section"] and s["url"].startswith("https://codelibrary.amlegal.com/") for s in env["sources"])
        assert "raise_on_error" not in vector_search.semantic_search.await_args.kwargs  # it always raises (Item 175)

    def test_qdrant_down_is_unavailable_not_empty(self, client, qdrant_down):
        t = tokens(client)
        env = _structured(call_tool(client, t["access_token"], "search_code", {"query": "ground floor residential"}))
        assert env["status"] == "unavailable" and "code" not in env
        assert "couldn't be checked" in env["warnings"][0]["must_say"]

    def test_section_qdrant_down_is_unavailable(self, client, qdrant_down):
        t = tokens(client)
        env = _structured(call_tool(client, t["access_token"], "get_code_section", {"section_id": "17-3-0403"}))
        assert env["status"] == "unavailable"

    def test_no_match_is_not_found(self, client, monkeypatch):
        from backend.retrieval import vector_search

        monkeypatch.setattr(vector_search, "semantic_search", AsyncMock(return_value=[]))
        t = tokens(client)
        env = _structured(call_tool(client, t["access_token"], "search_code", {"query": "dragons"}))
        assert env["status"] == "not_found"

    def test_the_search_raises_by_default_on_error(self, qdrant_down):
        """Item 175: the default used to be [] (read as "nothing matched"); every caller now gets the failure."""
        from backend.retrieval import vector_search

        with pytest.raises(vector_search.CodeSearchUnavailable):
            asyncio.run(vector_search.semantic_search("x"))

    def test_section_in_parts_with_amended_since(self, client, monkeypatch):
        from backend.legislation import currency
        from backend.retrieval import vector_search

        long = "".join(f"Row {i}: B3-2 | 2.2 | 1,000\n" for i in range(1500))
        monkeypatch.setattr(vector_search, "get_full_section", AsyncMock(return_value=_chunk("17-3-0403", long)))
        amendment = {"record": "O2026-0001", "passed_on": "2026-09-10", "title": "Amendment of Title 17",
                     "sections": ["17-3-0403"], "url": "https://chicityclerkelms.chicago.gov/Matter/x"}
        monkeypatch.setattr(currency, "amendments_touching", lambda sid, *a: [amendment])
        t = tokens(client)
        r = _result(call_tool(client, t["access_token"], "get_code_section", {"section_id": "§17-3-0403"}))
        env = r["structuredContent"]
        part = env["code"][0]
        assert part["truncated"] is True and part["next_start"] == len(part["text"])
        assert part["amended_since"][0]["record"] == "O2026-0001"
        assert {"amended_since", "continued"} <= {w["code"] for w in env["warnings"]}
        assert _size(r) < MAX_CHARS, _size(r)
        rest = _structured(call_tool(client, t["access_token"], "get_code_section",
                                     {"section_id": "17-3-0403", "start": part["next_start"]}))
        assert rest["code"][0]["text"] == long[part["next_start"]:part["next_start"] * 2]

    def test_bad_section_id(self, client):
        t = tokens(client)
        r = _result(call_tool(client, t["access_token"], "get_code_section", {"section_id": "DROP TABLE"}))
        assert r["isError"] is True

    def test_five_hits_under_size_cap(self, client, monkeypatch):
        from backend.retrieval import vector_search

        hits = [_chunk(f"17-3-040{i}", "x" * 5000, cross_references=[f"17-{j}-0100" for j in range(20)])
                for i in range(5)]
        monkeypatch.setattr(vector_search, "semantic_search", AsyncMock(return_value=hits))
        t = tokens(client)
        r = _result(call_tool(client, t["access_token"], "search_code", {"query": "bulk", "limit": 5}))
        assert len(r["structuredContent"]["code"]) == 5 and _size(r) < MAX_CHARS, _size(r)


# --- Sizes, logs, sign-in again --------------------------------------------------------------------------------


class TestSizesAndLogs:
    def test_profile_default_and_every_section_under_cap(self, client, scorecard):
        t = tokens(client)
        r = _result(call_tool(client, t["access_token"], "get_parcel_profile", {"pin": PIN}))
        assert _size(r) < MAX_CHARS, _size(r)
        for s in profile.SECTIONS:
            r = _result(call_tool(client, t["access_token"], "get_parcel_profile", {"pin": PIN, "sections": [s]}))
            assert _size(r) < MAX_CHARS, (s, _size(r))


    def test_no_plaintext_pin_address_or_query_in_any_log_row(self, client, scorecard, first_screen, monkeypatch):
        from backend.retrieval import vector_search

        monkeypatch.setattr(vector_search, "semantic_search", AsyncMock(return_value=[_chunk("17-3-0304")]))
        monkeypatch.setattr(vector_search, "get_full_section", AsyncMock(return_value=_chunk("17-3-0304")))
        t = tokens(client)
        call_tool(client, t["access_token"], "get_parcel_profile", {"pin": PIN})
        call_tool(client, t["access_token"], "screen_parcels", {"addresses": ["1601 N Milwaukee Ave"]})
        call_tool(client, t["access_token"], "search_code", {"query": "ground floor residential"})
        call_tool(client, t["access_token"], "get_code_section", {"section_id": "17-3-0304"})
        dump = json.dumps([_rows(f"SELECT * FROM {table}") for table in ("mcp_calls", "lot_opens")])
        assert len(_rows("SELECT * FROM mcp_calls")) == 4 and len(_rows("SELECT * FROM lot_opens")) == 1
        for needle in ("1431332", "1601", "Milwaukee", "ground floor", "17-3-0304"):
            assert needle not in dump, needle

    def test_account_gone_asks_chatgpt_to_sign_in_again(self, client, scorecard, monkeypatch):
        t = tokens(client)
        pro = {"id": "dev", "tier": "premium"}
        monkeypatch.setattr(server, "effective_user", AsyncMock(side_effect=[pro, pro, None]))
        r = _result(call_tool(client, t["access_token"], "get_parcel_profile", {"pin": PIN}))
        assert r["isError"] is True
        www = r["_meta"]["mcp/www_authenticate"]
        assert isinstance(www, list) and www[0].startswith("Bearer ") and "resource_metadata=" in www[0]

    def test_lapsed_plan_has_no_reauth_meta(self, client, scorecard, monkeypatch):
        t = tokens(client)
        pro = {"id": "dev", "tier": "premium"}
        monkeypatch.setattr(server, "effective_user", AsyncMock(side_effect=[pro, pro, {"id": "dev", "tier": "free"}]))
        r = _result(call_tool(client, t["access_token"], "get_parcel_profile", {"pin": PIN}))
        assert r["isError"] is True and "Pro plan has ended" in r["content"][0]["text"] and "_meta" not in r


# --- Limits ----------------------------------------------------------------------------------------------------


def _as_dev(monkeypatch):
    monkeypatch.setattr(server, "get_access_token", lambda: SimpleNamespace(subject="dev", client_id="c", claims={}))
    monkeypatch.setattr(server, "effective_user", AsyncMock(return_value={"id": "dev", "tier": "premium"}))


class TestLimits:
    async def test_fourth_simultaneous_call_refused(self, mcp_settings, store_db, monkeypatch):
        from backend.connector.envelope import Envelope

        _as_dev(monkeypatch)
        gate = asyncio.Event()

        async def slow(_t):
            await gate.wait()
            return Envelope(status="ok")
        running = [asyncio.create_task(server._run_tool("search_code", slow)) for _ in range(3)]
        await asyncio.sleep(0.05)
        fourth = await server._run_tool("search_code", slow)
        assert fourth.is_error and "3 calls at once" in fourth.content[0].text
        gate.set()
        assert all(not r.is_error for r in await asyncio.gather(*running))
        assert not (await server._run_tool("search_code", slow)).is_error  # room again
        cur = await db._get_db().execute("SELECT error_class FROM mcp_calls WHERE status = 'limited'")
        assert [r[0] for r in await cur.fetchall()] == ["concurrent"]

    async def test_thirty_first_call_in_a_minute_refused(self, mcp_settings, store_db, monkeypatch):
        from backend.connector.envelope import Envelope

        _as_dev(monkeypatch)

        async def quick(_t):
            return Envelope(status="ok")
        results = [await server._run_tool("find_parcel", quick) for _ in range(31)]
        assert [r.is_error for r in results] == [False] * 30 + [True]
        assert "30 calls a minute" in results[-1].content[0].text

    async def test_minute_window_slides(self, store_db):
        now = 1_800_000_000.0
        for i in range(30):
            (await limits.begin("u", units=1, now=now + i)).end()
        with pytest.raises(limits.LimitReached):
            await limits.begin("u", units=1, now=now + 59)
        (await limits.begin("u", units=1, now=now + 60.5)).end()

    async def test_daily_units(self, store_db):
        await store.log_call(user_id="u", client_id="c", tool="find_parcel", status="ok", ms=1, units=296)
        (await limits.begin("u", units=4)).end()
        with pytest.raises(limits.LimitReached) as exc:
            await limits.begin("u", units=5)
        assert exc.value.code == "daily_units" and exc.value.retry_after_s > 0

    async def test_monthly_units(self, store_db):
        now = time.time()
        day_start, month_start, _ = limits._bounds(now)
        await store.log_call(user_id="u", client_id="c", tool="find_parcel", status="ok", ms=1, units=2999)
        # Dated earlier this month but not today (or, on the 1st, the month's first second, which is today too).
        await db._get_db().execute("UPDATE mcp_calls SET created_at = ?", (max(month_start, day_start - 60),))
        if day_start > month_start:
            (await limits.begin("u", units=1, now=now)).end()
            with pytest.raises(limits.LimitReached) as exc:
                await limits.begin("u", units=2, now=now)
            assert exc.value.code == "monthly_units"
        # Next month the allowance is back.
        nxt = month_start + 32 * 86400
        (await limits.begin("u", units=5, now=nxt)).end()

    async def test_running_calls_reserve_their_units(self, store_db):
        await store.log_call(user_id="u", client_id="c", tool="get_parcel_profile", status="ok", ms=1, units=290)
        first = await limits.begin("u", units=5)
        with pytest.raises(limits.LimitReached):
            await limits.begin("u", units=10)
        first.end()

    def test_sixty_first_distinct_profile_refused(self, client, scorecard):
        async def fill():
            for i in range(lot_opens.LOTS_PER_DAY):
                assert await lot_opens.open_lot("dev", f"17{i:08d}0000")
        asyncio.run(fill())
        t = tokens(client)
        r = _result(call_tool(client, t["access_token"], "get_parcel_profile", {"pin": PIN}))
        assert r["isError"] is True and "60 different lots" in r["content"][0]["text"]
        assert scorecard["calls"] == 0
        assert _rows("SELECT units, error_class FROM mcp_calls") == [{"units": 0, "error_class": "daily_profiles"}]
        again = _result(call_tool(client, t["access_token"], "get_parcel_profile", {"pin": "17000000050000"}))
        assert not again.get("isError")  # a lot already opened today still works

    def test_global_cold_builds(self, client, scorecard):
        t = tokens(client)
        for _ in range(limits.COLD_BUILDS):
            assert limits.take_cold_slot()
        r = _result(call_tool(client, t["access_token"], "get_parcel_profile", {"pin": PIN}))
        assert r["isError"] is True and "other lots' Profiles" in r["content"][0]["text"]
        assert scorecard["calls"] == 0
        limits.give_cold_slot()
        assert _structured(call_tool(client, t["access_token"], "get_parcel_profile", {"pin": PIN}))["status"] == "ok"
        assert limits.cold_builds() == limits.COLD_BUILDS - 1  # the build gave its slot back


# --- The shared distinct-lot counter (schema v26) -------------------------------------------------------------


class TestLotOpens:
    async def test_shared_counter_hashes_only(self, store_db):
        for i in range(60):
            assert await lot_opens.open_lot("u1", f"14{i:08d}0000")
        assert not await lot_opens.open_lot("u1", "19999999990000")
        assert await lot_opens.open_lot("u1", "14000000051234")  # a unit of a lot already opened
        assert await lot_opens.open_lot("u2", "19999999990000")  # another account
        assert await lot_opens.opened_today("u1") == 60
        cur = await db._get_db().execute("SELECT * FROM lot_opens")
        dump = json.dumps([dict(r) for r in await cur.fetchall()])
        assert "1400000005" not in dump and "1999999999" not in dump

    async def test_old_days_and_keys_deleted(self, store_db):
        conn = db._get_db()
        await conn.execute("INSERT INTO lot_daily_keys VALUES ('2026-01-01', 'aa', 0)")
        await conn.execute("INSERT INTO lot_opens VALUES ('u1', '2026-01-01', 'h', 0)")
        await conn.commit()
        await lot_opens.open_lot("u1", PIN)
        cur = await conn.execute("SELECT day FROM lot_daily_keys")
        assert [r[0] for r in await cur.fetchall()] == [lot_opens.today()]
        cur = await conn.execute("SELECT COUNT(*) FROM lot_opens WHERE day = '2026-01-01'")
        assert (await cur.fetchone())[0] == 0

    async def test_schema_v26_and_account_deletion(self, store_db):
        conn = db._get_db()
        cur = await conn.execute("SELECT version FROM schema_version")
        assert (await cur.fetchone())[0] == 26
        await conn.execute("INSERT INTO users (id, email, name, tier, created_at, updated_at) VALUES ('u9', "
                           "'a@x.test', 'A', 'premium', 0, 0)")
        await conn.commit()
        await lot_opens.open_lot("u9", PIN)
        await db.delete_user_account("u9")
        cur = await conn.execute("SELECT COUNT(*) FROM lot_opens WHERE user_id = 'u9'")
        assert (await cur.fetchone())[0] == 0

    async def test_call_log_pruned_after_90_days(self, store_db):
        await store.log_call(user_id="u", client_id="c", tool="find_parcel", status="ok", ms=1)
        await db._get_db().execute("UPDATE mcp_calls SET created_at = created_at - 91 * 86400")
        await store.log_call(user_id="u", client_id="c", tool="find_parcel", status="ok", ms=1)
        assert await store.prune_calls() == 1

    async def test_call_logger_prunes_once_a_day(self, store_db, monkeypatch):
        """The prune runs from the call logger (startup runs before the database opens): the first logged call
        after a restart prunes, the next ones within a day don't."""
        conn = db._get_db()
        await conn.execute("INSERT INTO mcp_calls (user_id, client_id, tool, status, ms, units, created_at) "
                           "VALUES ('u', 'c', 'find_parcel', 'ok', 1, 1, ?)", (int(time.time()) - 91 * 86400,))
        await conn.commit()
        monkeypatch.setattr(store, "_next_prune", 0.0)
        await store.log_call(user_id="u", client_id="c", tool="find_parcel", status="ok", ms=1)
        cur = await conn.execute("SELECT COUNT(*) FROM mcp_calls")
        assert (await cur.fetchone())[0] == 1  # the old row is gone, the new one kept
        await conn.execute("INSERT INTO mcp_calls (user_id, client_id, tool, status, ms, units, created_at) "
                           "VALUES ('u', 'c', 'find_parcel', 'ok', 1, 1, ?)", (int(time.time()) - 91 * 86400,))
        await conn.commit()
        await store.log_call(user_id="u", client_id="c", tool="find_parcel", status="ok", ms=1)
        cur = await conn.execute("SELECT COUNT(*) FROM mcp_calls")
        assert (await cur.fetchone())[0] == 3  # within the day: not pruned again

    def test_startup_does_no_database_work(self, mcp_settings, monkeypatch, caplog):
        """With the flag on, the connector's startup handler must not touch the database (main's startup,
        registered after it, is what opens it)."""
        from backend import connector

        def _closed():
            raise RuntimeError("Database not initialized")
        monkeypatch.setattr(db, "_get_db", _closed)
        a = FastAPI()
        assert connector.install(a)
        with TestClient(a):
            pass
        assert "prune failed" not in caplog.text and "Database not initialized" not in caplog.text


# --- get_deep_analysis (Phase 2, Items 160-161) ----------------------------------------------------------------

FIXTURES = REPO / "backend/tests/fixtures/mcp"


def _deep_report(*, table_only: bool = False, **reg):
    """A Deep analysis report for 1601 N Milwaukee: B3-2 standards from the committed zoning cache (AI-read
    setbacks and notes), or the Title 17 table only. Built by hand: the real path is mocked below."""
    from backend.models import (ContextObject, DevelopmentPotential, PropertySummary, RegulatorySummary, ReportData,
                                SaleRecord, WardInfo, ZoningSummary)
    from backend.models import NeighborhoodSummary as NS
    from backend.report_builder import _compute_approval_pathway
    from backend.zoning_cache import get_cached_zoning_standards
    from backend.zoning_extract import standards_from_definitions

    std = standards_from_definitions("B3-2") if table_only else get_cached_zoning_standards("B3-2")
    w, d = 0.00012, 0.00045
    outline = {"type": "Polygon", "coordinates": [[[-87.6773, 41.9103], [-87.6773 + w, 41.9103],
                                                   [-87.6773 + w, 41.9103 + d], [-87.6773, 41.9103 + d],
                                                   [-87.6773, 41.9103]]]}
    prop = PropertySummary(pin14=PIN, land_sqft=11951, land_sqft_source="geometry", bldg_sqft=4800,
                           parcel_geometry=outline, assessed_value=60000, estimated_annual_tax=21000,
                           sales_history=[SaleRecord(date="2019-06-01", price=1_250_000, deed_type="Warranty")])
    ctx = ContextObject(
        community_area=24, community_area_name="West Town", resolved_address="1601 N Milwaukee Ave",
        parcel_pin=PIN, parcel_resolution="authoritative", parcel_zoning=ZoningSummary(zone_class="B3-2"),
        property=prop, regulatory=RegulatorySummary(**reg), neighborhood=NS(ward=WardInfo(ward=1, alderman="A. Person")),
    )
    report = ReportData(address="1601 N Milwaukee Ave", lat=41.9103, lon=-87.6773, context=ctx, zoning_standards=std,
                        development_potential=DevelopmentPotential(max_buildable_sqft=26292,
                                                                   development_surplus_sqft=21492),
                        resolved_pin=PIN, resolved_confidence="authoritative",
                        adjacent_zoning={"north": "B3-2", "east": "RS-3", "south": None},
                        far_utilization={"existing_sqft": 4800, "allowed_sqft": 26292, "far": 2.2,
                                         "utilization_pct": 18, "unused_sqft": 21492, "vacant": False},
                        opportunities=[{"signal": "Underbuilt for its district", "detail": "18% of the FAR is used.",
                                        "category": "zoning"}],
                        constraints=[{"signal": "Landmark district", "detail": "Exterior changes need review.",
                                      "category": "regulatory"}],
                        estimated_land_value={"low": 1_195_100, "high": 1_673_140, "low_per_sqft": 100,
                                              "high_per_sqft": 140, "sample_size": 4})
    report.approval_pathway = _compute_approval_pathway(report)
    return report


@pytest.fixture
def deep_path(monkeypatch, resolution):
    """The Deep analysis data path, mocked at ``_fetch_report_data``; records each call's switches and token.
    A model client reached anywhere fails the test."""
    from backend import report_builder
    from backend.connector import deep
    from backend.retrieval.socrata import MCP_APP_TOKEN

    deep.clear_state()
    seen = {"calls": [], "delay": 0.0, "report": _deep_report, "raise": None}

    async def fake_fetch(lat, lon, address, **kw):
        seen["calls"].append({**kw, "token": MCP_APP_TOKEN.get()})
        if seen["delay"]:
            await asyncio.sleep(seen["delay"])
        if seen["raise"]:
            raise seen["raise"]
        return seen["report"](), None, None

    def no_model(*a, **k):
        raise AssertionError("the connector's Deep analysis reached a model client")

    monkeypatch.setattr(report_builder, "_fetch_report_data", fake_fetch)
    from backend import llm
    monkeypatch.setattr(llm, "tracked_create", no_model)
    monkeypatch.setattr(llm, "tracked_stream", no_model)
    yield seen
    deep.clear_state()


class TestDeepAnalysis:
    def test_default_sections(self, client, deep_path):
        t = tokens(client)
        r = _result(call_tool(client, t["access_token"], "get_deep_analysis", {"pin": PIN}))
        env = r["structuredContent"]
        assert env["status"] == "ok" and env["identity"]["pin"] == PIN and env["sections"] == ["build", "approval"]
        facts = {f["id"]: f for f in env["facts"]}
        # AI-read, never a code rule (Item 161), with the section the extraction read.
        sb = facts["zoning.setbacks"]
        assert sb["kind"] == "ai_read" and sb["section"] == "17-3-0400" and sb["value"]["rear_ft"] == 30
        assert facts["zoning.notes"]["kind"] == "ai_read" and len(facts["zoning.notes"]["value"]) <= deep_mod().NOTES_MAX
        assert facts["zoning.parking"]["kind"] == "unknown"  # the cache has no parking for B3-2
        assert not [f for f in env["facts"] if f["kind"] == "code_rule" and f["id"].startswith(
            ("zoning.setbacks", "zoning.parking", "zoning.notes", "zoning.permitted", "zoning.special"))]
        ai = next(w for w in env["warnings"] if w["code"] == "ai_read")
        assert "read from the code text by AI" in ai["must_say"] and "§17-3-0400" in ai["must_say"]
        assert facts["zoning.far"]["kind"] == "code_rule" and facts["zoning.far"]["section"] == "17-3-0403-A"
        assert facts["zoning.unit_yield"]["arithmetic"].endswith("= 11.95 → 11")
        assert facts["deep.max_floor_area"]["arithmetic"] == "FAR 2.2 × 11,951 sq ft lot = 26,292 sq ft"
        assert facts["deep.floor_area_used"]["value"] == 18
        assert facts["deep.buildable_footprint"]["kind"] == "calculation"
        assert "AI-read setbacks" in facts["deep.buildable_footprint"]["caveat"]
        assert facts["deep.adjacent_zoning"]["value"] == {"north": "B3-2", "east": "RS-3"}
        path = facts["deep.approval_pathway"]
        assert path["kind"] == "calculation" and "not a City determination" in path["caveat"]
        assert facts["deep.for"]["value"][0]["signal"] == "Underbuilt for its district"
        assert facts["deep.against"]["kind"] == "calculation"
        assert facts["neighborhood.ward"]["value"] == 1 and facts["deep.planned_development"]["value"] is False
        todo = facts["deep.not_checked"]  # the buyer's own checks, one unknown (Item 166)
        assert todo["kind"] == "unknown" and all(w in todo["reason"] for w in ("title", "survey", "utility", "soil"))
        assert facts["section.money"]["kind"] == "unknown" and "deep.last_sale" not in facts
        assert facts["building_code"]["kind"] == "unknown"
        assert any("17-3-0400" in (s.get("section") or "").split(", ") for s in env["sources"])
        assert all(s["url"].startswith("https://") for s in env["sources"])
        assert env["view_on_urbanlayer"] == f"{ORIGIN}/scorecard?pin={PIN}&utm_source=mcp"
        assert "AI reading" in r["content"][0]["text"]

    def test_no_walk_score_no_model_and_mcp_token(self, client, deep_path):
        t = tokens(client)
        env = _structured(call_tool(client, t["access_token"], "get_deep_analysis",
                                    {"pin": PIN, "sections": ["build", "approval", "money", "market"]}))
        call = deep_path["calls"][0]
        assert call["walkscore"] is False and call["rasters"] is False and call["language"] == "en"
        assert call["token"] == "mcp-token"
        assert "walkscore" not in json.dumps(env).lower()

    def test_table_only_standards_claim_no_ai_reading(self, client, deep_path):
        deep_path["report"] = lambda: _deep_report(table_only=True)
        t = tokens(client)
        env = _structured(call_tool(client, t["access_token"], "get_deep_analysis", {"pin": PIN}))
        facts = {f["id"]: f for f in env["facts"]}
        assert not [f for f in env["facts"] if f["kind"] == "ai_read"]
        assert facts["zoning.setbacks"]["kind"] == "unknown" and "deep.buildable_footprint" not in facts
        assert not any(w["code"] == "ai_read" for w in env["warnings"])

    def test_money_and_market(self, client, deep_path):
        t = tokens(client)
        env = _structured(call_tool(client, t["access_token"], "get_deep_analysis",
                                    {"pin": PIN, "sections": ["money", "market"]}))
        facts = {f["id"]: f for f in env["facts"]}
        assert facts["deep.last_sale"] == {**facts["deep.last_sale"], "kind": "record",
                                           "value": {"price": 1_250_000, "date": "2019-06-01"}}
        lv = facts["deep.land_value"]
        assert lv["kind"] == "calculation" and lv["value"] == {"low": 1_195_100, "high": 1_673_140}
        assert "4 vacant-land sales" in lv["arithmetic"]
        costs = facts["deep.costs"]
        assert costs["kind"] == "unknown" and "own numbers" in costs["reason"]
        dump = json.dumps(env)
        assert "build_cost" not in dump and "cap_rate" not in dump  # the calculator's assumptions never ride along
        assert facts["section.build"]["kind"] == "unknown" and "zoning.setbacks" not in facts

    def test_unknown_building_area_is_not_vacant(self, client, deep_path):
        """The report's synthesis reads a missing building area as 0 ("vacant lot"); the connector says unknown and
        drops the vacant signal for a lot that isn't vacant-land class (1601 N Milwaukee has two stories)."""
        from backend import report_i18n

        vacant = report_i18n.make_translator("en")("oc.vacant_full.signal")

        def report():
            r = _deep_report()
            r.context.property.bldg_sqft = None
            r.context.property.bldg_class = "5-17"
            r.opportunities.append({"signal": vacant, "detail": "no existing structure", "category": "zoning"})
            return r
        deep_path["report"] = report
        t = tokens(client)
        env = _structured(call_tool(client, t["access_token"], "get_deep_analysis", {"pin": PIN}))
        facts = {f["id"]: f for f in env["facts"]}
        assert facts["deep.floor_area_used"]["kind"] == "unknown"
        assert vacant not in json.dumps(env)

    def test_unchecked_overlays_are_unknown_not_false(self, client, deep_path):
        deep_path["report"] = lambda: _deep_report(unchecked_overlays=["planned_development", "landmark_building"])
        t = tokens(client)
        env = _structured(call_tool(client, t["access_token"], "get_deep_analysis", {"pin": PIN}))
        facts = {f["id"]: f for f in env["facts"]}
        assert facts["deep.planned_development"]["kind"] == "unknown" and facts["deep.landmark"]["kind"] == "unknown"

    def test_refuses_an_address_and_unknown_sections(self, client, deep_path):
        t = tokens(client)
        r = _result(call_tool(client, t["access_token"], "get_deep_analysis", {"pin": "1601 N Milwaukee Ave"}))
        assert r["isError"] is True and "find_parcel" in r["content"][0]["text"]
        r = _result(call_tool(client, t["access_token"], "get_deep_analysis", {"pin": PIN, "sections": ["costs"]}))
        assert r["isError"] is True
        assert deep_path["calls"] == []

    def test_cold_then_warm_units_and_one_lot_with_the_profile(self, client, deep_path, scorecard):
        t = tokens(client)
        _structured(call_tool(client, t["access_token"], "get_deep_analysis", {"pin": PIN}))
        _structured(call_tool(client, t["access_token"], "get_deep_analysis", {"pin": PIN, "sections": ["money"]}))
        _structured(call_tool(client, t["access_token"], "get_parcel_profile", {"pin": PIN}))
        assert len(deep_path["calls"]) == 1
        assert [r["units"] for r in _rows("SELECT units FROM mcp_calls ORDER BY id")] == [5, 1, 5]
        assert len(_rows("SELECT * FROM lot_opens")) == 1  # the same lot on both tools is one of the 60

    def test_sixty_first_lot_refused(self, client, deep_path):
        async def fill():
            for i in range(lot_opens.LOTS_PER_DAY):
                assert await lot_opens.open_lot("dev", f"17{i:08d}0000")
        asyncio.run(fill())
        t = tokens(client)
        r = _result(call_tool(client, t["access_token"], "get_deep_analysis", {"pin": PIN}))
        assert r["isError"] is True and "60 different lots" in r["content"][0]["text"]
        assert deep_path["calls"] == []

    def test_past_deadline_building_then_cached(self, client, deep_path, monkeypatch):
        from backend.connector import deep

        assert deep.DEADLINE_S <= 40
        monkeypatch.setattr(deep, "DEADLINE_S", 0.2)
        deep_path["delay"] = 0.6
        t = tokens(client)
        env = _structured(call_tool(client, t["access_token"], "get_deep_analysis", {"pin": PIN}))
        assert env["status"] == "building" and env["retry_after_s"] == deep.RETRY_AFTER_S
        assert not [f for f in env["facts"] if f["kind"] != "unknown"]
        time.sleep(0.8)
        assert _structured(call_tool(client, t["access_token"], "get_deep_analysis", {"pin": PIN}))["status"] == "ok"
        assert len(deep_path["calls"]) == 1
        assert [(r["status"], r["units"]) for r in _rows("SELECT status, units FROM mcp_calls ORDER BY id")] == [
            ("building", 5), ("ok", 1)]

    def test_cold_build_slots_shared_with_profiles(self, client, deep_path):
        for _ in range(limits.COLD_BUILDS):
            assert limits.take_cold_slot()
        t = tokens(client)
        r = _result(call_tool(client, t["access_token"], "get_deep_analysis", {"pin": PIN}))
        assert r["isError"] is True and "Try again in a minute" in r["content"][0]["text"]
        assert deep_path["calls"] == []

    def test_not_found(self, client, deep_path):
        deep_path["raise"] = HTTPException(status_code=404, detail="PIN not found")
        t = tokens(client)
        assert _structured(call_tool(client, t["access_token"], "get_deep_analysis", {"pin": PIN}))["status"] == \
            "not_found"

    def test_report_path_threads_the_walk_score_switch(self, monkeypatch):
        from backend import main, report_builder

        seen = {}

        async def fake_scorecard(*a, walkscore=True, **kw):
            seen["walkscore"] = walkscore
            raise StopAsyncIteration
        monkeypatch.setattr(main, "_fetch_scorecard_data", fake_scorecard)
        with pytest.raises(StopAsyncIteration):
            asyncio.run(report_builder._fetch_report_data(41.9, -87.67, "x", pin=PIN, rasters=False, walkscore=False))
        assert seen["walkscore"] is False

    def test_recorded_1601_milwaukee_sizes(self):
        """PRD §6: default results ≤ 16k characters, measured as Item 151 did (structured JSON + text) on the
        connector's own kept copy of 1601 N Milwaukee, recorded from public sources 2026-12-05."""
        from backend.connector import deep

        kept = json.loads((FIXTURES / "deep_kept_1601_milwaukee_2026-12-05.json").read_text())
        sizes = {}
        for secs in (list(deep.DEFAULT_SECTIONS), *[[s] for s in deep.SECTIONS], ["money", "market"]):
            env = deep.envelope_for(kept, secs)
            sizes[",".join(secs)] = env.size(deep.summary_text(env))
        assert all(v < MAX_CHARS for v in sizes.values()), sizes


def deep_mod():
    from backend.connector import deep
    return deep


# --- neighborhood_snapshot (Phase 2, Item 162) -----------------------------------------------------------------


def _neighborhood_summary(**over):
    from backend.models import CensusTractDemographics, DivvyAccess, NeighborhoodSummary, TransitAccess, WardInfo

    tract = CensusTractDemographics(
        tract_fips="17031241600", tract_name="Census Tract 2416", acs_period="2020–2024", acs_release="acs2024_5yr",
        census_reporter_url="https://censusreporter.org/profiles/14000US17031241600",
        population=4200, median_household_income=118000, vacancy_rate=6.1, owner_occupied_pct=38.0,
        moe={"population": 410, "median_household_income": 14000, "vacancy_rate": 3.9, "owner_occupied_pct": 6.0},
        cv={"population": 0.06, "median_household_income": 0.07, "vacancy_rate": 0.39, "owner_occupied_pct": 0.1})
    data = dict(census_tract=tract, ward=WardInfo(ward=1, alderman="A. Person"),
                transit=TransitAccess(nearest_cta_rail="Damen (Blue)", cta_rail_distance_mi=0.2),
                divvy=DivvyAccess(nearest_station="Milwaukee & Wood", distance_mi=0.1, stations_within_radius=4,
                                  radius_mi=0.5))
    data.update(over)
    return NeighborhoodSummary(**data)


@pytest.fixture
def area(monkeypatch, resolution):
    from backend.retrieval import neighborhood as nb
    from backend.retrieval.socrata import MCP_APP_TOKEN

    seen = {"calls": [], "summary": _neighborhood_summary, "resolution": resolution}

    async def fake_domain(lat, lon, **kw):
        seen["calls"].append({**kw, "token": MCP_APP_TOKEN.get()})
        return seen["summary"]()

    monkeypatch.setattr(nb, "neighborhood_domain", fake_domain)
    return seen


class TestNeighborhood:
    def test_snapshot(self, client, area):
        t = tokens(client)
        r = _result(call_tool(client, t["access_token"], "neighborhood_snapshot", {"address": "1601 N Milwaukee Ave"}))
        env = r["structuredContent"]
        call = area["calls"][0]
        assert call["include_walkscore"] is False and call["address"] is None and call["token"] == "mcp-token"
        assert call["community_area"] == 24
        facts = {f["id"]: f for f in env["facts"]}
        assert facts["geo.community_area"]["value"] == "West Town"
        assert facts["neighborhood.ward"]["kind"] == "record" and facts["neighborhood.ward"]["value"] == 1
        assert facts["neighborhood.transit"]["value"] == "Damen (Blue)"
        assert facts["area.tract.median_household_income"]["value"] == 118000
        assert facts["parcel.zoning"]["kind"] == "unknown" and "get_parcel_profile" in facts["parcel.zoning"]["reason"]
        codes = {w["code"] for w in env["warnings"]}
        assert "survey_estimates" in codes
        # The high-CV vacancy rate is treated as the Profile treats it (withheld or captioned), never plain.
        vac = facts.get("area.tract.vacancy_rate")
        assert vac is None or vac["kind"] == "unknown" or "low confidence" in (vac.get("caveat") or "").lower()
        assert "walkscore" not in json.dumps(env).lower()
        assert "West Town" in r["content"][0]["text"]
        assert _rows("SELECT units, tool FROM mcp_calls") == [{"units": 2, "tool": "neighborhood_snapshot"}]
        assert _rows("SELECT * FROM lot_opens") == []  # area figures: not one of the 60 lots

    def test_by_pin_and_failed_source(self, client, area):
        area["summary"] = lambda: _neighborhood_summary(data_gaps=["traffic counts couldn't be checked"])
        t = tokens(client)
        env = _structured(call_tool(client, t["access_token"], "neighborhood_snapshot", {"pin": PIN}))
        assert env["status"] == "partial" and env["identity"]["pin"] == PIN
        assert "traffic counts" in next(w for w in env["warnings"] if w["code"] == "unchecked")["must_say"]

    def test_approximate_point(self, client, area):
        area["resolution"]["rl"] = {"pin": None, "confidence": "approximate", "method": "geocode_nearest"}
        t = tokens(client)
        env = _structured(call_tool(client, t["access_token"], "neighborhood_snapshot",
                                    {"address": "1600 N Milwaukee Ave"}))
        assert env["status"] == "approximate" and env["identity"]["pin"] is None and area["calls"]
        assert "geocoder's point" in next(w for w in env["warnings"] if w["code"] == "approximate")["must_say"]

    def test_bad_input(self, client, area):
        t = tokens(client)
        r = _result(call_tool(client, t["access_token"], "neighborhood_snapshot",
                              {"address": "1601 N Milwaukee Ave", "pin": PIN}))
        assert r["isError"] is True and area["calls"] == []
        assert _rows("SELECT status, units FROM mcp_calls") == [{"status": "bad_input", "units": 0}]

    def test_recorded_1601_milwaukee_size(self):
        from backend.connector import neighborhood

        rec = json.loads((FIXTURES / "neighborhood_1601_milwaukee_2026-12-05.json").read_text())
        env = neighborhood.envelope_for(rec["entries"], data_gaps=rec["data_gaps"], approximate=False, pin=PIN,
                                        address="1601 N Milwaukee Ave")
        assert env.size(neighborhood.summary_text(env)) < MAX_CHARS
        assert not [k for k in rec["entries"] if "walkscore" in k]


# --- Phase 2 data fixes from the live test of 2026-12-10 (Items 164-167) ---------------------------------------


def _kept_1601() -> dict:
    return json.loads((FIXTURES / "deep_kept_1601_milwaukee_2026-12-05.json").read_text())


def _neighborhood_1601() -> dict:
    return json.loads((FIXTURES / "neighborhood_1601_milwaukee_2026-12-05.json").read_text())


# The County's sales row for PIN 14313320180000 (Assessor - Parcel Sales wvhk-k5uv, read 2026-12-10): one deed sold
# 5 parcels (160000, 170000, 180000 and two more) for $18,350,000.
_MULTI_SALE_ROW = {"pin": "14313320180000", "sale_date": "2008-03-01T00:00:00.000", "sale_price": "18350000",
                   "deed_type": "Warranty", "is_multisale": True, "num_parcels_sale": "5.0",
                   "sale_filter_less_than_10k": False, "sale_filter_deed_type": False}


class TestPhase2DataFixes:
    def test_county_row_says_how_many_parcels_one_deed_sold(self):
        from backend.retrieval.property import arms_length, parcels_in_sale

        assert parcels_in_sale(_MULTI_SALE_ROW) == 5 and arms_length(_MULTI_SALE_ROW) is False
        assert parcels_in_sale({"is_multisale": "false"}) == 1
        assert parcels_in_sale({"is_multisale": "true"}) == 2  # several, count not given
        assert parcels_in_sale({}) is None

    def test_site_inputs_never_take_a_multi_parcel_price_as_the_lots(self):
        """The Deep analysis tab's starting land price (``inputs.last_sale``) is this lot's own sale; the group sale
        rides beside it (Item 164)."""
        from backend import deep_inputs
        from backend.models import PropertySummary, SaleRecord

        multi = SaleRecord(date="2008-03-01", price=18_350_000, deed_type="Warranty", parcels_in_sale=5)
        own = SaleRecord(date="2001-05-01", price=400_000, deed_type="Warranty", parcels_in_sale=1)
        prop = PropertySummary(pin14=PIN, sales_history=[multi, own])
        last = deep_inputs._last_sale(prop)
        assert last == {"price": 400_000, "date": "2001-05-01", "deed_type": "Warranty"}
        assert deep_inputs._multi_parcel_sale(prop, last)["parcels"] == 5
        only = PropertySummary(pin14=PIN, sales_history=[multi])
        assert deep_inputs._last_sale(only) is None and deep_inputs._multi_parcel_sale(only, None)["price"] == 18_350_000
        newer_own = PropertySummary(pin14=PIN, sales_history=[multi, SaleRecord(date="2015-01-01", price=900_000)])
        assert deep_inputs._multi_parcel_sale(newer_own, deep_inputs._last_sale(newer_own)) is None

    def test_multi_parcel_sale_through_the_tool(self, client, deep_path):
        from backend.models import SaleRecord

        def report():
            r = _deep_report()
            r.context.property.sales_history = [
                SaleRecord(date="2008-03-01", price=18_350_000, deed_type="Warranty", parcels_in_sale=5),
                SaleRecord(date="2001-05-01", price=400_000, deed_type="Warranty", parcels_in_sale=1)]
            return r
        deep_path["report"] = report
        t = tokens(client)
        env = _structured(call_tool(client, t["access_token"], "get_deep_analysis", {"pin": PIN, "sections": ["money"]}))
        facts = {f["id"]: f for f in env["facts"]}
        assert facts["deep.last_sale"]["value"] == {"price": 400_000, "date": "2001-05-01"}
        assert facts["deep.multi_parcel_sale"]["value"] == {"price": 18_350_000, "date": "2008-03-01", "parcels": 5}
        say = next(w for w in env["warnings"] if w["code"] == "multi_parcel_sale")["must_say"]
        assert "$18,350,000 sale on 2008-03-01" in say and "5 parcels" in say and "not this lot alone" in say

    def test_recorded_1601_milwaukee_last_sale(self):
        from backend.connector import deep

        env = deep.envelope_for(_kept_1601(), ["money"]).dump()
        facts = {f["id"]: f for f in env["facts"]}
        assert facts["deep.last_sale"]["kind"] == "unknown"
        assert facts["deep.multi_parcel_sale"]["kind"] == "record" and facts["deep.multi_parcel_sale"]["value"][
            "parcels"] == 5
        assert any(w["code"] == "multi_parcel_sale" for w in env["warnings"])

    @pytest.mark.parametrize("n", [1, 2])
    def test_no_median_below_three_sales(self, n):
        """Below 3 sales the Profile withholds the comps median; the Deep analysis gives no summary either (the live
        result gave a $310,000 median of 2 sales while saying no median is meaningful, Item 165)."""
        from backend.connector import deep

        kept = _kept_1601()
        kept["money"]["comp_valuation"].update(sample_size=n, median_sale_price=310_000, price_range_min=290_000,
                                               price_range_max=330_000)
        env = deep.envelope_for(kept, ["money"]).dump()
        facts = {f["id"]: f for f in env["facts"]}
        assert "deep.nearby_sales" not in facts and "310000" not in json.dumps(env)
        assert facts["property.comps.median_price"]["kind"] == "unknown"
        assert "withheld" in facts["property.comps.median_price"]["reason"]

    def test_median_from_three_sales_names_its_basis(self):
        from backend.connector import deep

        kept = _kept_1601()
        kept["money"]["comp_valuation"].update(sample_size=5, median_sale_price=815_000,
                                               comp_basis="Class 5xx sales within 0.55 mi, last 3 yr (n=5)")
        kept["provenance"]["property.comps.median_price"].update(confidence="standard", confidence_reasons=[])
        facts = {f["id"]: f for f in deep.envelope_for(kept, ["money"]).dump()["facts"]}
        ns = facts["deep.nearby_sales"]
        assert ns["value"]["median_sale_price"] == 815_000 and ns["caveat"].startswith("Class 5xx sales within 0.55 mi")
        assert "a condominium unit counts" in ns["caveat"]

        # A whole-lot subject's comps leave unit PINs out, and the caveat says so (Item 173).
        kept["money"]["comp_valuation"]["units_excluded"] = True
        facts = {f["id"]: f for f in deep.envelope_for(kept, ["money"]).dump()["facts"]}
        caveat = facts["deep.nearby_sales"]["caveat"]
        assert "whole lots only (condominium units left out)" in caveat
        assert "a condominium unit counts" not in caveat

    def test_neighborhood_facts_carry_their_margins(self):
        """The warning asks for the margin with a figure, so each survey figure carries it (Item 166)."""
        from backend.connector import neighborhood

        rec = _neighborhood_1601()
        env = neighborhood.envelope_for(rec["entries"], data_gaps=[], approximate=False, pin=PIN, address=None)
        facts = {f.id: f for f in env.facts}
        assert facts["area.tract.median_household_income"].moe == 26074
        assert facts["area.tract.vacancy_rate"].moe == 5.7
        assert facts["area.rent.community_area"].moe == 159
        assert facts["area.rent.2_bedrooms"].moe == 530
        assert facts["area.rent.trend"].moe is None  # a change's dollar margin beside a percent: left out
        assert all(facts[k].moe is not None for k in facts if k.startswith("area.tract.") and facts[k].kind != "unknown")
        say = next(w for w in env.warnings if w.code == "survey_estimates").must_say
        assert "moe" in say and "90%" in say
        # No survey figure, no request for a margin.
        env = neighborhood.envelope_for({k: v for k, v in rec["entries"].items() if k.startswith("geo.")},
                                        data_gaps=[], approximate=False, pin=PIN, address=None)
        assert not any(w.code == "survey_estimates" for w in env.warnings)

    def test_sales_trend_is_the_series_or_nothing(self):
        from backend.connector import facts as F
        from backend.connector import neighborhood

        rec = _neighborhood_1601()
        # The recorded entries carry only the number of years (6): with no series at hand the fact is dropped.
        env = neighborhood.envelope_for(F.with_sales_series(rec["entries"], None), data_gaps=[], approximate=False,
                                        pin=PIN, address=None)
        assert "area.sales.trend" not in {f.id for f in env.facts}
        trend = {"groups": {"condo": [{"year": "2024", "median": 560000, "n": 801},
                                      {"year": "2025", "median": 585000, "n": 779}],
                            "two_to_six": [{"year": "2024", "median": None, "n": 12},
                                           {"year": "2025", "median": 960000, "n": 265}],
                            "single_family": [{"year": "2025", "median": 1_100_000, "n": 20}]}}
        out = F.with_sales_series(rec["entries"], trend)
        assert out["area.sales.trend"]["value"] == {
            "condo": [{"year": "2024", "median": 560000, "n": 801}, {"year": "2025", "median": 585000, "n": 779}],
            "two_to_six": [{"year": "2025", "median": 960000, "n": 265}]}  # a withheld or under-30 year is left out
        assert rec["entries"]["area.sales.trend"]["value"] == 6  # the input is not changed

    def test_sales_trend_through_the_tool_and_the_profile(self, client, area):
        from backend.models import RentEvidence, SalesTrend, SaleYear

        st = SalesTrend(community_area=24, years=["2024", "2025"],
                        groups={"condo": [SaleYear(year="2024", median=560000, n=801),
                                          SaleYear(year="2025", median=585000, n=779)]})
        area["summary"] = lambda: _neighborhood_summary(rent=RentEvidence(sales_trend=st))
        t = tokens(client)
        env = _structured(call_tool(client, t["access_token"], "neighborhood_snapshot", {"pin": PIN}))
        fact = next(f for f in env["facts"] if f["id"] == "area.sales.trend")
        assert fact["value"]["condo"][1] == {"year": "2025", "median": 585000, "n": 779}
        kept = profile.slim({"provenance": {"area.sales.trend": {"value": 2, "tier": "official_record"}},
                             "context": {"neighborhood": {"rent": {"sales_trend": st.model_dump()}}}})
        assert kept["provenance"]["area.sales.trend"]["value"]["condo"][0]["median"] == 560000

    def test_caveats_are_joined_as_sentences(self):
        from backend.connector import deep, neighborhood
        from backend.connector.facts import join_caveats

        rec = _neighborhood_1601()
        env = neighborhood.envelope_for(rec["entries"], data_gaps=[], approximate=False, pin=PIN, address=None)
        vac = next(f for f in env.facts if f.id == "area.tract.vacancy_rate")
        assert vac.caveat == ("ACS 2020–2024 5-year (acs2024_5yr); margin of error is in percentage points. Low "
                              "confidence: the margin of error is large next to the estimate.")
        for e in (env, deep.envelope_for(_kept_1601(), list(deep.SECTIONS))):
            assert ".;" not in json.dumps(e.dump(), ensure_ascii=False)
        assert join_caveats("a.", None, "low confidence") == "A. Low confidence."
        assert join_caveats(None, "") is None

    def test_zoning_cache_notes_read_the_right_district(self):
        """Hand corrections to the AI-read notes (Item 167): no district is said to be another, and the B/C notes
        give their own dash row of §17-3-0400 (lot area per unit, efficiency share), never dash 3's transit-served
        increases on another dash."""
        import re

        cache = json.loads((Path(__file__).parents[2] / "ingestion/data/zoning_cache.json").read_text())["entries"]
        assert cache["B3-2"]["standards"]["notes"][0].startswith("B3-2 is the B3 district with dash-2")
        mla = {"1": "2,500", "1.5": "1,350", "2": "1,000", "3": "400", "5": "200"}
        eff = {"1": 10, "1.5": 15, "2": 20, "3": 20, "5": 30}
        for zone, entry in cache.items():
            for note in entry["standards"].get("notes") or []:
                assert not re.search(r"\brefers to\b|not found in provided text", note), (zone, note)
                if not re.match(r"^[BC]\d-", zone):
                    continue
                dash = zone.split("-", 1)[1]
                m = re.search(r"lot area per (?:dwelling )?unit(?!s? for (?:efficiency|SRO))\D*?([\d,]+) sq", note, re.I)
                if m and "reduced" not in note.lower():
                    assert m.group(1) == mla[dash], (zone, note)
                e = re.search(r"(\d+)% of total (?:residential )?units", note)
                if e and "efficiency" in note.lower():
                    assert int(e.group(1)) == eff[dash], (zone, note)
                if dash != "3" and re.search(r"increase (?:FAR|to 3\.5)|height increases available", note):
                    assert "dash-3 districts only" in note, (zone, note)

    def test_all_four_sections_under_the_cap(self):
        """All four sections of 1601 N Milwaukee came to 18.2k on 2026-12-10; now under 16k, every must_say kept."""
        from backend.connector import deep

        kept = _kept_1601()
        env = deep.envelope_for(kept, list(deep.SECTIONS))
        assert env.size(deep.summary_text(env)) < MAX_CHARS
        notes = next(f for f in env.facts if f.id == "zoning.notes")
        assert len(notes.value) == len(kept["ai"]["notes"])  # this lot fits without the compact fallback
        hud = next(f for f in env.facts if f.id == "area.rent.hud_safmr")
        assert set(hud.value) == {"studio", "1_bedroom", "2_bedrooms", "3_bedrooms", "4_bedrooms"}
        assert not [f for f in env.facts if f.id.startswith("area.rent.hud_safmr.")]
        code = [s for s in env.sources if s.section]
        assert len(code) == 1 and "17-3-0400" in code[0].section and "2-120-740" in code[0].section

    def test_an_oversized_result_is_rebuilt_compact_never_losing_a_warning(self):
        from backend.connector import deep

        kept = _kept_1601()
        kept["ai"]["notes"] = [f"Note {i}: " + "a long reading of the code text " * 12 for i in range(30)]
        kept["against"] = [{"signal": f"Constraint {i}", "detail": "x" * 400} for i in range(12)]
        kept["for"] = [{"signal": f"Signal {i}", "detail": "y" * 400} for i in range(12)]
        full = deep.envelope_for(kept, list(deep.SECTIONS), compact=True)
        env = deep.envelope_for(kept, list(deep.SECTIONS))
        assert env.size(deep.summary_text(env)) < MAX_CHARS
        notes = next(f for f in env.facts if f.id == "zoning.notes")
        assert len(notes.value) == deep.COMPACT_NOTES_MAX and "6 of 30 shown" in notes.caveat
        assert [w.must_say for w in env.warnings] == [w.must_say for w in full.warnings]
        assert {w.code for w in env.warnings} >= {"ai_read", "multi_parcel_sale", "withheld", "note.landmark"}
