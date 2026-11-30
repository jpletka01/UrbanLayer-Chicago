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
        assert "low confidence" in facts["area.tract.vacancy_rate"]["caveat"]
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
        assert vector_search.semantic_search.await_args.kwargs["raise_on_error"] is True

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

    def test_chat_search_still_answers_empty_on_error(self, qdrant_down):
        from backend.retrieval import vector_search

        assert asyncio.run(vector_search.semantic_search("x")) == []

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
