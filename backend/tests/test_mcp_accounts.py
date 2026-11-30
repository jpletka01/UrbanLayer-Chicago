"""The connector's account-facing endpoints (PRD §4, decision Items 154-158): ``/api/connector`` (what /connect and
Settings ask), the signed-in account's connections, and revoking one from Settings.

Reuses the Phase 0 fixtures (a fresh app with the connector installed, the site's CSRF middleware, a temp
database). Nothing touches the network; no model.
"""

from __future__ import annotations

import asyncio
import json
import time
from unittest.mock import AsyncMock

import pytest

from backend import db
from backend.connector import accounts, oauth, store
from backend.tests import test_mcp_connector as base
from backend.tests.test_mcp_connector import CC, RESOURCE, WEB, _boot, rpc, tokens

# The Phase 0 fixtures, shared by name.
mcp_settings, store_db, app, client = base.mcp_settings, base.store_db, base.app, base.client


def _family_of(access_token: str) -> str:
    async def _q():
        row = await store.access_token_row(access_token)
        return row["family"]
    return asyncio.run(_q())


class TestStatus:
    def test_reports_url_and_allowed(self, client):
        r = client.get("/api/connector")
        assert r.status_code == 200
        assert r.json() == {"url": RESOURCE, "signed_in": True, "allowed": True, "pro": True}

    def test_off_the_allowlist(self, client, mcp_settings):
        mcp_settings.mcp_allowed_users = "someone-else"
        assert client.get("/api/connector").json()["allowed"] is False

    def test_signed_out(self, client, monkeypatch):
        monkeypatch.setattr(oauth.auth, "get_current_user", AsyncMock(return_value=None))
        body = client.get("/api/connector").json()
        assert body["signed_in"] is False and body["allowed"] is False and body["url"] == RESOURCE


class TestConnections:
    def test_lists_one_row_per_family_with_allowlist_name(self, client):
        t = tokens(client)
        tokens(client)
        r = client.get("/api/connector/connections")
        assert r.status_code == 200
        rows = r.json()["connections"]
        assert len(rows) == 2
        assert {row["client"] for row in rows} == {"Claude"}
        fam = _family_of(t["access_token"])
        row = next(x for x in rows if x["id"] == fam)
        assert abs(row["connected_at"] - time.time()) < 60
        assert row["last_used_at"] is None
        # A tool call stamps "last used" (server.py calls touch_family for each allowed call).
        asyncio.run(store.touch_family(fam))
        row = next(x for x in client.get("/api/connector/connections").json()["connections"] if x["id"] == fam)
        assert row["last_used_at"] is not None

    def test_rotation_keeps_one_row(self, client):
        t = tokens(client)
        r = client.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": t["refresh_token"],
                                              "client_id": WEB, "resource": RESOURCE})
        assert r.status_code == 200, r.text
        rows = client.get("/api/connector/connections").json()["connections"]
        assert len(rows) == 1

    def test_only_this_accounts_families(self, client):
        tokens(client)
        asyncio.run(store.issue_new_family(user_id="u2", client_id=CC, scope="parcels.read", resource=RESOURCE))
        rows = client.get("/api/connector/connections").json()["connections"]
        assert len(rows) == 1

    def test_revoked_and_expired_not_listed(self, client):
        t1 = tokens(client)
        tokens(client)
        asyncio.run(store.revoke_token(t1["refresh_token"], client_id=WEB))

        async def _expire_all_refresh():
            await db._get_db().execute("UPDATE oauth_tokens SET expires_at = ? WHERE kind = 'refresh'",
                                       (int(time.time()) - 1,))
            await db._get_db().commit()
        assert len(client.get("/api/connector/connections").json()["connections"]) == 1
        asyncio.run(_expire_all_refresh())
        assert client.get("/api/connector/connections").json()["connections"] == []

    def test_unlisted_client_shows_its_host(self, mcp_settings):
        mcp_settings.mcp_client_ids = json.dumps({WEB: "Claude"})
        assert accounts._client_name("https://example.org/client.json") == "example.org"
        assert accounts._client_name(WEB) == "Claude"

    def test_signed_out_is_401(self, client, monkeypatch):
        monkeypatch.setattr(oauth.auth, "get_current_user", AsyncMock(return_value=None))
        assert client.get("/api/connector/connections").status_code == 401
        assert client.delete(f"/api/connector/connections/{'a' * 32}").status_code in (401, 403)


class TestRevokeFromSettings:
    def test_after_revoke_the_next_call_fails(self, client):
        t = tokens(client)
        assert rpc(client, "tools/list", token=t["access_token"]).status_code == 200
        fam = _family_of(t["access_token"])
        r = client.delete(f"/api/connector/connections/{fam}")
        assert r.status_code == 200 and r.json() == {"ok": True}
        r = rpc(client, "tools/list", token=t["access_token"])
        assert r.status_code == 401 and "resource_metadata=" in r.headers["www-authenticate"]
        # The refresh token is dead too: the client can't quietly reconnect.
        r = client.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": t["refresh_token"],
                                              "client_id": WEB, "resource": RESOURCE})
        assert r.status_code == 400 and r.json()["error"] == "invalid_grant"
        assert client.get("/api/connector/connections").json()["connections"] == []

    def test_revoke_leaves_other_connections(self, client):
        t1, t2 = tokens(client), tokens(client)
        client.delete(f"/api/connector/connections/{_family_of(t1['access_token'])}")
        assert rpc(client, "tools/list", token=t2["access_token"]).status_code == 200

    def test_another_accounts_family_is_404_and_untouched(self, client):
        other = asyncio.run(store.issue_new_family(user_id="u2", client_id=CC, scope="parcels.read",
                                                   resource=RESOURCE))
        fam = _family_of(other.access_token)
        assert client.delete(f"/api/connector/connections/{fam}").status_code == 404
        assert asyncio.run(store.access_token_row(other.access_token)) is not None

    @pytest.mark.parametrize("fam", ["nope", "0" * 32, "A" * 32])
    def test_unknown_or_malformed_is_404(self, client, fam):
        assert client.delete(f"/api/connector/connections/{fam}").status_code == 404

    def test_twice_is_404(self, client):
        t = tokens(client)
        fam = _family_of(t["access_token"])
        assert client.delete(f"/api/connector/connections/{fam}").status_code == 200
        assert client.delete(f"/api/connector/connections/{fam}").status_code == 404

    def test_needs_the_sites_csrf_header(self, client, monkeypatch):
        t = tokens(client)
        fam = _family_of(t["access_token"])
        monkeypatch.setattr("backend.auth._auth_enabled", lambda: True)
        monkeypatch.setattr(oauth.auth, "get_current_user", AsyncMock(return_value={"id": "dev", "tier": "admin"}))
        client.cookies.clear()
        client.cookies.set("csrf_token", "abc")
        assert client.delete(f"/api/connector/connections/{fam}").status_code == 403
        assert client.delete(f"/api/connector/connections/{fam}", headers={"X-CSRF-Token": "abc"}).status_code == 200


_PROBE_OFF = """
import sys, json
from fastapi.testclient import TestClient
import backend.main as m
c = TestClient(m.app)
codes = {
    "status": c.get("/api/connector").status_code,
    "list": c.get("/api/connector/connections").status_code,
    "revoke": c.delete("/api/connector/connections/" + "a" * 32,
                       headers={"X-CSRF-Token": "x"}, cookies={"csrf_token": "x"}).status_code,
}
print(json.dumps({"mcp_imported": "mcp" in sys.modules, "codes": codes}))
"""


class TestFlagOff:
    def test_endpoints_404_with_the_flag_off(self):
        r = _boot({"MCP_ENABLED": "false"}, _PROBE_OFF)
        assert r.returncode == 0, r.stderr[-2000:]
        out = json.loads(r.stdout.strip().splitlines()[-1])
        assert out["mcp_imported"] is False
        assert set(out["codes"].values()) == {404}, out


class TestAuthMeSwitch:
    """The site asks /api/connector only when /api/auth/me says the connector is on, so with the flag off no page
    makes a request that 404s (found by the live sweep after #291)."""

    def _me(self, monkeypatch, on: bool) -> dict:
        from fastapi.testclient import TestClient

        from backend import main
        monkeypatch.setattr(main.get_settings(), "mcp_enabled", on)
        r = TestClient(main.app).get("/api/auth/me")  # no `with`: the app's startup preloads aren't run
        assert r.status_code == 200
        return r.json()

    def test_key_absent_with_the_flag_off(self, monkeypatch):
        assert "connector" not in self._me(monkeypatch, False)

    def test_key_true_with_the_flag_on(self, monkeypatch):
        assert self._me(monkeypatch, True)["connector"] is True
