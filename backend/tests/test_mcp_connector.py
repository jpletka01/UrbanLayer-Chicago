"""The MCP connector, Phase 0 (PRD §7, §11; decision Items 139, 141+): the authorization server, the restricted
Client ID Metadata Document fetch, the token store, the /mcp resource server and find_parcel.

Every network call is mocked: client documents and key sets come from the cache tables or an httpx MockTransport,
signing keys are made in the test (ChatGPT's real key set is a recorded fixture), and parcel resolution is
patched. No model, no Walk Score, no Socrata.
"""

from __future__ import annotations

import asyncio
import functools
import json
import os
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import db
from backend.config import get_settings
from backend.connector import assertion, cimd, config, oauth, store
from backend.connector.envelope import MAX_CHARS

ORIGIN = "https://urbanlayer.test"
RESOURCE = f"{ORIGIN}/mcp"
CC = cimd.CLAUDE_CODE
WEB = "https://claude.ai/oauth/web-client-metadata"  # stand-in for claude.ai's unpublished URL
WEB_REDIRECT = "https://claude.ai/api/mcp/auth_callback"
REPO = Path(__file__).resolve().parents[2]

CC_DOC = {"client_id": CC, "client_name": "Claude Code", "redirect_uris": ["http://localhost/callback",
          "http://127.0.0.1/callback"], "grant_types": ["authorization_code", "refresh_token"],
          "response_types": ["code"], "token_endpoint_auth_method": "none"}
WEB_DOC = {"client_id": WEB, "client_name": "Claude", "redirect_uris": [WEB_REDIRECT, "http://localhost/callback"],
           "token_endpoint_auth_method": "none"}


# --- Fixtures ------------------------------------------------------------------------------------------------


@pytest.fixture
def mcp_settings(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "mcp_enabled", True)
    monkeypatch.setattr(s, "mcp_public_url", ORIGIN)
    monkeypatch.setattr(s, "mcp_allowed_users", "dev")
    monkeypatch.setattr(s, "mcp_client_ids", json.dumps({CC: "Claude Code", WEB: "Claude"}))
    monkeypatch.setattr(s, "mcp_socrata_app_token", "mcp-token")
    oauth.clear_limits()
    yield s
    oauth.clear_limits()


@pytest_asyncio.fixture
async def store_db(tmp_path):
    settings = MagicMock()
    settings.db_path = str(tmp_path / "test.db")
    settings.upload_dir = tmp_path / "uploads"
    settings.report_store_dir = tmp_path / "reports"
    with patch("backend.db.get_settings", return_value=settings):
        await db.init_db()
        await store.cache_client(CC, json.dumps(CC_DOC), 3600)
        await store.cache_client(WEB, json.dumps(WEB_DOC), 3600)
        yield
        await db.close_db()


@pytest.fixture
def app(mcp_settings, store_db, monkeypatch):
    """A fresh app with the site's CSRF middleware and the connector installed (flag on)."""
    from backend import connector, main

    monkeypatch.setattr(main, "_CSRF_EXEMPT_PATHS", main._CSRF_EXEMPT_PATHS | connector.CSRF_EXEMPT_PATHS)
    a = FastAPI()
    a.add_middleware(main.CSRFMiddleware)
    assert connector.install(a)
    return a


@pytest.fixture
def client(app):
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as c:
        yield c


def pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    return verifier, oauth.s256(verifier)


def auth_params(**over) -> dict:
    verifier, challenge = pkce()
    p = {"response_type": "code", "client_id": WEB, "redirect_uri": WEB_REDIRECT, "code_challenge": challenge,
         "code_challenge_method": "S256", "state": "st-123", "scope": "parcels.read offline_access",
         "resource": RESOURCE}
    p.update(over)
    p = {k: v for k, v in p.items() if v is not None}
    p["_verifier"] = verifier
    return p


def get_code(c: TestClient, **over) -> tuple[str, str, dict]:
    """Authorize + approve. (code, verifier, query of the redirect)."""
    p = auth_params(**over)
    verifier = p.pop("_verifier")
    r = c.get("/oauth/authorize", params=p)
    assert r.status_code == 200, r.text
    rid = re.search(r'data-request="([^"]+)"', r.text).group(1)
    d = c.post("/oauth/authorize/decision", json={"request": rid, "decision": "approve"})
    assert d.status_code == 200, d.text
    q = parse_qs(urlsplit(d.json()["redirect"]).query)
    return q["code"][0], verifier, q


def exchange(c: TestClient, code: str, verifier: str, **over):
    form = {"grant_type": "authorization_code", "code": code, "code_verifier": verifier, "client_id": WEB,
            "redirect_uri": WEB_REDIRECT, "resource": RESOURCE}
    form.update(over)
    return c.post("/oauth/token", data={k: v for k, v in form.items() if v is not None})


def tokens(c: TestClient) -> dict:
    code, verifier, _ = get_code(c)
    r = exchange(c, code, verifier)
    assert r.status_code == 200, r.text
    return r.json()


MCP_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


def rpc(c: TestClient, method: str, params: dict | None = None, *, token: str | None = None, cookies=None,
        rid: int = 1):
    headers = dict(MCP_HEADERS)
    if token:
        headers["Authorization"] = f"Bearer {token}"
    body = {"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}}
    if cookies:
        c.cookies.update(cookies)
    try:
        return c.post("/mcp", headers=headers, json=body)
    finally:
        if cookies:
            c.cookies.clear()


def call_tool(c: TestClient, token: str, name: str, args: dict):
    init = rpc(c, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                 "clientInfo": {"name": "test", "version": "1"}}, token=token)
    assert init.status_code == 200, init.text
    return rpc(c, "tools/call", {"name": name, "arguments": args}, token=token, rid=2)


# --- Metadata ------------------------------------------------------------------------------------------------


class TestMetadata:
    def test_protected_resource(self, client):
        for path in ("/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp"):
            r = client.get(path)
            assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
            body = r.json()
            assert body["resource"] == RESOURCE
            assert body["authorization_servers"] == [ORIGIN]
            assert body["scopes_supported"] == ["parcels.read"]  # never offline_access here

    def test_authorization_server(self, client):
        body = client.get("/.well-known/oauth-authorization-server").json()
        assert body["issuer"] == ORIGIN
        assert body["authorization_endpoint"] == f"{ORIGIN}/oauth/authorize"
        assert body["token_endpoint"] == f"{ORIGIN}/oauth/token"
        assert body["revocation_endpoint"] == f"{ORIGIN}/oauth/revoke"
        assert body["code_challenge_methods_supported"] == ["S256"]
        assert body["client_id_metadata_document_supported"] is True
        assert body["token_endpoint_auth_methods_supported"] == ["none", "private_key_jwt"]
        assert body["token_endpoint_auth_signing_alg_values_supported"] == ["RS256", "ES256"]
        assert body["revocation_endpoint_auth_methods_supported"] == ["none", "private_key_jwt"]
        assert body["scopes_supported"] == ["parcels.read", "offline_access"]
        assert body["authorization_response_iss_parameter_supported"] is True
        assert "registration_endpoint" not in body


# --- Client ID Metadata Documents ----------------------------------------------------------------------------


def _transport(handler):
    return httpx.MockTransport(handler)


def _doc_response(doc: dict | bytes, status: int = 200, headers: dict | None = None):
    content = doc if isinstance(doc, bytes) else json.dumps(doc).encode()
    return httpx.Response(status, content=content, headers=headers or {"content-type": "application/json"})


@pytest.fixture
def public_dns(monkeypatch):
    async def _resolve(host, port):
        return "160.79.104.10"
    monkeypatch.setattr(cimd, "_resolve_public", _resolve)


class TestClientMetadata:
    async def test_unlisted_client_id_refused(self, mcp_settings, store_db, caplog):
        with pytest.raises(cimd.ClientRejected) as e:
            await cimd.get_client("https://evil.example/client.json")
        assert e.value.reason == "not_allowlisted"
        assert "https://evil.example/client.json" in caplog.text  # Phase 0 records what clients send

    async def test_fetch_validates_and_caches(self, mcp_settings, store_db, public_dns):
        seen = {}

        def handler(request):
            seen["url"] = str(request.url)
            seen["host"] = request.headers["host"]
            seen["sni"] = request.extensions.get("sni_hostname")
            return _doc_response(CC_DOC, headers={"content-type": "application/json", "cache-control": "max-age=999999"})

        await db._get_db().execute("DELETE FROM oauth_client_cache")
        got = await cimd.get_client(CC, transport=_transport(handler))
        assert got.name == "Claude Code" and "http://localhost/callback" in got.redirect_uris
        # The connection goes to the checked address; Host and SNI carry the real name.
        assert seen["url"].startswith("https://160.79.104.10/") and seen["host"] == "claude.ai"
        assert seen["sni"] == "claude.ai"
        cur = await db._get_db().execute("SELECT expires_at - fetched_at FROM oauth_client_cache WHERE client_id = ?",
                                         (CC,))
        assert (await cur.fetchone())[0] == cimd.MAX_CACHE_S  # capped at 24 h

    async def test_redirect_during_fetch_refused(self, public_dns):
        t = _transport(lambda r: httpx.Response(302, headers={"location": "http://169.254.169.254/"}))
        with pytest.raises(cimd.ClientRejected) as e:
            await cimd._fetch(CC, transport=t)
        assert e.value.reason == "redirect"

    async def test_private_address_refused(self, monkeypatch):
        async def fake_getaddrinfo(host, port, type=0):
            return [(2, 1, 6, "", ("10.0.0.5", port))]
        loop = asyncio.get_running_loop()
        monkeypatch.setattr(loop, "getaddrinfo", fake_getaddrinfo)
        with pytest.raises(cimd.ClientRejected) as e:
            await cimd._fetch(CC, transport=_transport(lambda r: _doc_response(CC_DOC)))
        assert e.value.reason == "non_public_address"

    async def test_mixed_dns_answer_refused(self, monkeypatch):
        async def fake_getaddrinfo(host, port, type=0):
            return [(2, 1, 6, "", ("160.79.104.10", port)), (2, 1, 6, "", ("127.0.0.1", port))]
        monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", fake_getaddrinfo)
        with pytest.raises(cimd.ClientRejected):
            await cimd._resolve_public("claude.ai", 443)

    @pytest.mark.parametrize("addr", ["127.0.0.1", "169.254.169.254", "192.168.1.1", "::1", "fd00::1", "0.0.0.0",
                                      "::ffff:10.0.0.1", "100.64.0.1", "224.0.0.1"])
    def test_non_public_addresses(self, addr):
        assert not cimd._public(addr)

    def test_public_address(self):
        assert cimd._public("160.79.104.10") and cimd._public("2606:4700::1111")

    async def test_document_over_32kb_refused(self, public_dns):
        big = json.dumps({**CC_DOC, "pad": "x" * (40 * 1024)}).encode()
        for headers in ({}, {"content-length": str(len(big))}):
            t = _transport(lambda r, h=headers: httpx.Response(200, content=big, headers=h))
            with pytest.raises(cimd.ClientRejected) as e:
                await cimd._fetch(CC, transport=t)
            assert e.value.reason == "too_large"

    def test_client_id_must_equal_url(self):
        with pytest.raises(cimd.ClientRejected) as e:
            cimd.parse_document(CC, json.dumps({**CC_DOC, "client_id": "https://claude.ai/other"}))
        assert e.value.reason == "client_id_mismatch"

    @pytest.mark.parametrize("bad", [b"[]", b"not json", json.dumps({**CC_DOC, "redirect_uris": []}).encode(),
                                     json.dumps({k: v for k, v in CC_DOC.items() if k != "client_name"}).encode(),
                                     json.dumps({**CC_DOC, "token_endpoint_auth_method": "client_secret_basic"}).encode()])
    def test_structure_checked(self, bad):
        with pytest.raises(cimd.ClientRejected):
            cimd.parse_document(CC, bad)

    def test_chatgpt_private_key_jwt_document_accepted(self):
        doc = {"client_id": cimd.CHATGPT, "client_name": "ChatGPT", "token_endpoint_auth_method": "private_key_jwt",
               "redirect_uris": ["https://chatgpt.com/connector_platform_oauth_redirect"],
               "grant_types": ["authorization_code", "refresh_token"]}
        assert cimd.parse_document(cimd.CHATGPT, json.dumps(doc)) == (
            "https://chatgpt.com/connector_platform_oauth_redirect",)

    def test_not_https_refused(self):
        with pytest.raises(cimd.ClientRejected):
            asyncio.run(cimd._fetch("http://claude.ai/oauth/claude-code-client-metadata"))

    def test_cache_seconds(self):
        assert cimd.cache_seconds("max-age=60") == 60
        assert cimd.cache_seconds("public, max-age=999999") == cimd.MAX_CACHE_S
        assert cimd.cache_seconds("no-store") == 0
        assert cimd.cache_seconds(None) == cimd.DEFAULT_CACHE_S

    def test_redirects_exact(self):
        web = cimd.Client(WEB, "Claude", tuple(WEB_DOC["redirect_uris"]))
        assert web.redirect_allowed(WEB_REDIRECT)
        assert not web.redirect_allowed(WEB_REDIRECT + "/")
        assert not web.redirect_allowed("https://claude.ai/api/mcp/auth_callback?x=1")
        assert not web.redirect_allowed("https://evil.example/cb")

    def test_loopback_any_port_for_claude_code_only(self):
        code = cimd.Client(CC, "Claude Code", tuple(CC_DOC["redirect_uris"]))
        assert code.redirect_allowed("http://localhost:3118/callback")
        assert code.redirect_allowed("http://127.0.0.1:55555/callback")
        assert not code.redirect_allowed("http://localhost:3118/other")
        assert not code.redirect_allowed("https://localhost:3118/callback")
        # Another client listing loopback in its document still can't use it on another port.
        web = cimd.Client(WEB, "Claude", tuple(WEB_DOC["redirect_uris"]))
        assert not web.redirect_allowed("http://localhost:3118/callback")

    def test_unlisted_redirect_shown_as_page_not_redirected(self, client):
        p = auth_params(redirect_uri="https://evil.example/cb")
        p.pop("_verifier")
        r = client.get("/oauth/authorize", params=p)
        assert r.status_code == 400 and "location" not in r.headers

    def test_unlisted_client_shown_as_page(self, client):
        p = auth_params(client_id="https://evil.example/c.json")
        p.pop("_verifier")
        r = client.get("/oauth/authorize", params=p)
        assert r.status_code == 400 and "location" not in r.headers


# --- Authorization endpoint ----------------------------------------------------------------------------------


class TestAuthorize:
    def test_success_carries_code_state_and_iss(self, client):
        code, _, q = get_code(client)
        assert code and q["state"] == ["st-123"] and q["iss"] == [ORIGIN]

    @pytest.mark.parametrize("over,error", [
        ({"code_challenge_method": "plain"}, "invalid_request"),
        ({"code_challenge_method": None}, "invalid_request"),
        ({"code_challenge": None}, "invalid_request"),
        ({"response_type": "token"}, "unsupported_response_type"),
        ({"resource": "https://other.example/mcp"}, "invalid_target"),
        ({"scope": "admin"}, "invalid_scope"),
    ])
    def test_errors_redirect_with_iss_and_state(self, client, over, error):
        p = auth_params(**over)
        p.pop("_verifier")
        r = client.get("/oauth/authorize", params=p)
        assert r.status_code == 302
        q = parse_qs(urlsplit(r.headers["location"]).query)
        assert q["error"] == [error] and q["iss"] == [ORIGIN] and q["state"] == ["st-123"]

    def test_cancel_redirects_access_denied_with_iss(self, client):
        p = auth_params()
        p.pop("_verifier")
        rid = re.search(r'data-request="([^"]+)"', client.get("/oauth/authorize", params=p).text).group(1)
        d = client.post("/oauth/authorize/decision", json={"request": rid, "decision": "cancel"})
        q = parse_qs(urlsplit(d.json()["redirect"]).query)
        assert q["error"] == ["access_denied"] and q["iss"] == [ORIGIN] and "code" not in q

    def test_uppercase_resource_host_accepted(self, client):
        code, verifier, _ = get_code(client, resource="HTTPS://URBANLAYER.TEST/mcp")
        assert exchange(client, code, verifier).status_code == 200

    def test_missing_resource_defaults_to_canonical(self, client):
        code, verifier, _ = get_code(client, resource=None)
        assert exchange(client, code, verifier, resource=None).status_code == 200

    def test_signed_out_sees_sign_in_then_returns(self, client, monkeypatch):
        monkeypatch.setattr(oauth.auth, "get_current_user", AsyncMock(return_value=None))
        p = auth_params()
        p.pop("_verifier")
        r = client.get("/oauth/authorize", params=p)
        assert r.status_code == 200 and "Sign in to connect Claude" in r.text
        assert "next=%2Foauth%2Fauthorize%3Frequest%3D" in r.text or "Sign-in isn" in r.text

    def test_free_account_stopped_at_consent(self, client, monkeypatch):
        free = {"id": "dev", "tier": "free", "email": "a@example.com"}
        monkeypatch.setattr(oauth.auth, "get_current_user", AsyncMock(return_value=free))
        p = auth_params()
        p.pop("_verifier")
        r = client.get("/oauth/authorize", params=p)
        assert r.status_code == 403 and "part of Pro" in r.text and "data-request" not in r.text

    def test_free_account_cannot_approve_a_parked_request(self, client, monkeypatch):
        p = auth_params()
        p.pop("_verifier")
        rid = re.search(r'data-request="([^"]+)"', client.get("/oauth/authorize", params=p).text).group(1)
        monkeypatch.setattr(oauth.auth, "get_current_user",
                            AsyncMock(return_value={"id": "dev", "tier": "free"}))
        d = client.post("/oauth/authorize/decision", json={"request": rid, "decision": "approve"})
        assert parse_qs(urlsplit(d.json()["redirect"]).query)["error"] == ["access_denied"]

    def test_account_off_the_allowlist_refused(self, client, mcp_settings, monkeypatch):
        monkeypatch.setattr(mcp_settings, "mcp_allowed_users", "someone-else")
        p = auth_params()
        p.pop("_verifier")
        r = client.get("/oauth/authorize", params=p)
        assert r.status_code == 403 and "Not available" in r.text

    def test_consent_shows_allowlist_name_not_document_name(self, client, store_db):
        p = auth_params()
        p.pop("_verifier")
        r = client.get("/oauth/authorize", params=p)
        assert "Connect Claude to UrbanLayer" in r.text and "claude.ai" in r.text

    def test_decision_needs_csrf_header(self, client, monkeypatch):
        p = auth_params()
        p.pop("_verifier")
        rid = re.search(r'data-request="([^"]+)"', client.get("/oauth/authorize", params=p).text).group(1)
        monkeypatch.setattr("backend.auth._auth_enabled", lambda: True)
        monkeypatch.setattr(oauth.auth, "get_current_user", AsyncMock(return_value={"id": "dev", "tier": "admin"}))
        client.cookies.clear()
        client.cookies.set("csrf_token", "abc")
        r = client.post("/oauth/authorize/decision", json={"request": rid, "decision": "approve"})
        assert r.status_code == 403  # the site's middleware
        r = client.post("/oauth/authorize/decision", json={"request": rid, "decision": "approve"},
                        headers={"X-CSRF-Token": "abc"})
        assert r.status_code == 200 and "code=" in r.json()["redirect"]

    def test_per_ip_limit(self, client, monkeypatch):
        monkeypatch.setattr(oauth, "IP_LIMIT_PER_MIN", 3)
        p = auth_params()
        p.pop("_verifier")
        codes = [client.get("/oauth/authorize", params=p).status_code for _ in range(4)]
        assert codes[-1] == 429


# --- Token endpoint ------------------------------------------------------------------------------------------


class TestToken:
    def test_code_exchange(self, client):
        body = tokens(client)
        assert body["token_type"] == "Bearer" and body["expires_in"] == 3600 and body["scope"] == "parcels.read"
        assert body["access_token"] and body["refresh_token"]

    def test_code_used_twice_refused(self, client):
        code, verifier, _ = get_code(client)
        assert exchange(client, code, verifier).status_code == 200
        r = exchange(client, code, verifier)
        assert r.status_code == 400 and r.json()["error"] == "invalid_grant"

    def test_expired_code_refused(self, client):
        code, verifier, _ = get_code(client)
        asyncio.run(_age_codes())
        assert exchange(client, code, verifier).json()["error"] == "invalid_grant"

    def test_wrong_verifier_refused_and_code_burned(self, client):
        code, verifier, _ = get_code(client)
        assert exchange(client, code, pkce()[0]).json()["error"] == "invalid_grant"
        assert exchange(client, code, verifier).json()["error"] == "invalid_grant"

    def test_wrong_redirect_or_client_refused(self, client):
        code, verifier, _ = get_code(client)
        assert exchange(client, code, verifier, redirect_uri="http://localhost/callback").json()["error"] == \
            "invalid_grant"
        code, verifier, _ = get_code(client)
        assert exchange(client, code, verifier, client_id=CC).json()["error"] == "invalid_grant"

    def test_wrong_resource_on_token_request_refused(self, client):
        code, verifier, _ = get_code(client)
        assert exchange(client, code, verifier, resource="https://other.example/mcp").json()["error"] == \
            "invalid_target"

    def test_unlisted_client_refused(self, client):
        code, verifier, _ = get_code(client)
        r = exchange(client, code, verifier, client_id="https://evil.example/c.json")
        assert r.status_code == 401 and r.json()["error"] == "invalid_client"

    def test_json_body_refused(self, client):
        r = client.post("/oauth/token", json={"grant_type": "authorization_code"})
        assert r.status_code == 400 and r.json()["error"] == "invalid_request"

    def test_token_endpoint_is_csrf_exempt(self, client, monkeypatch):
        code, verifier, _ = get_code(client)
        # With sign-in on, a cookie-less form post without the CSRF header still reaches the endpoint.
        monkeypatch.setattr("backend.auth._auth_enabled", lambda: True)
        client.cookies.clear()
        r = exchange(client, code, verifier)
        assert r.status_code == 200

    def test_refresh_rotates(self, client):
        t = tokens(client)
        r = client.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": t["refresh_token"],
                                              "client_id": WEB, "resource": RESOURCE})
        assert r.status_code == 200
        t2 = r.json()
        assert t2["refresh_token"] != t["refresh_token"] and t2["access_token"] != t["access_token"]

    def test_refresh_reuse_revokes_family(self, client, caplog):
        t = tokens(client)
        form = {"grant_type": "refresh_token", "refresh_token": t["refresh_token"], "client_id": WEB}
        t2 = client.post("/oauth/token", data=form).json()
        r = client.post("/oauth/token", data=form)  # the old one again
        assert r.status_code == 400 and r.json()["error"] == "invalid_grant"
        assert "refresh_reuse" in caplog.text and "successor_used=False" in caplog.text
        # The whole family is gone: the successor refresh and the access tokens.
        r = client.post("/oauth/token", data={**form, "refresh_token": t2["refresh_token"]})
        assert r.json()["error"] == "invalid_grant"
        assert rpc(client, "tools/list", token=t2["access_token"]).status_code == 401

    async def test_simultaneous_refreshes(self, mcp_settings, store_db, caplog):
        issued = await store.issue_new_family(user_id="dev", client_id=WEB, scope="parcels.read", resource=RESOURCE)
        results = await asyncio.gather(
            *[store.rotate_refresh(issued.refresh_token, client_id=WEB, resource=RESOURCE) for _ in range(2)],
            return_exceptions=True)
        # As written in §7: one rotates, the other counts as reuse, which revokes the family (the winner's too).
        # Depending on the interleaving the winner is told so ("revoked") or gets a pair that is already dead.
        assert sum(isinstance(r, store.RefreshRefused) and r.reuse for r in results) == 1
        for r in results:
            if isinstance(r, store.IssuedTokens):
                assert await store.access_token_row(r.access_token) is None
        assert "refresh_reuse" in caplog.text
        assert await _active_in_family(issued.refresh_token) == 0

    async def test_revoke_between_rotation_and_insert_kills_the_new_pair(self, mcp_settings, store_db,
                                                                         monkeypatch):
        """Revoke in Settings (or reuse, or account deletion) landing while a refresh is mid-rotation must not
        leave the refresh's new pair alive."""
        issued = await store.issue_new_family(user_id="dev", client_id=WEB, scope="parcels.read", resource=RESOURCE)
        real_insert = store._insert_pair

        async def revoke_first(conn, **kw):
            await store.revoke_user("dev")  # runs after the rotation's UPDATE, before its inserts
            await real_insert(conn, **kw)

        monkeypatch.setattr(store, "_insert_pair", revoke_first)
        with pytest.raises(store.RefreshRefused) as exc:
            await store.rotate_refresh(issued.refresh_token, client_id=WEB, resource=RESOURCE)
        assert exc.value.reason == "revoked"
        assert await _active_in_family(issued.refresh_token) == 0

    def test_refresh_other_client_refused(self, client):
        t = tokens(client)
        r = client.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": t["refresh_token"],
                                              "client_id": CC})
        assert r.json()["error"] == "invalid_grant"

    def test_unsupported_grant(self, client):
        r = client.post("/oauth/token", data={"grant_type": "client_credentials", "client_id": WEB})
        assert r.json()["error"] == "unsupported_grant_type"

    def test_secrets_stored_as_hashes(self, client):
        t = tokens(client)

        async def _rows():
            cur = await db._get_db().execute("SELECT token_hash FROM oauth_tokens")
            return [r[0] for r in await cur.fetchall()]
        hashes = asyncio.run(_rows())
        assert t["access_token"] not in hashes and store.digest(t["access_token"]) in hashes


async def _active_in_family(refresh_token: str) -> int:
    conn = db._get_db()
    cur = await conn.execute(
        "SELECT COUNT(*) FROM oauth_tokens WHERE state = 'active' AND family = "
        "(SELECT family FROM oauth_tokens WHERE token_hash = ?)", (store.digest(refresh_token),))
    return (await cur.fetchone())[0]


async def _age_codes():
    await db._get_db().execute("UPDATE oauth_codes SET expires_at = ?", (int(time.time()) - 1,))
    await db._get_db().commit()


# --- Revocation ----------------------------------------------------------------------------------------------


class TestRevoke:
    def test_revoke_then_call_fails(self, client):
        t = tokens(client)
        assert rpc(client, "tools/list", token=t["access_token"]).status_code == 200
        r = client.post("/oauth/revoke", data={"token": t["refresh_token"], "client_id": WEB})
        assert r.status_code == 200
        r = rpc(client, "tools/list", token=t["access_token"])
        assert r.status_code == 401 and "resource_metadata=" in r.headers["www-authenticate"]

    def test_unknown_token_same_answer(self, client):
        assert client.post("/oauth/revoke", data={"token": "nope", "client_id": WEB}).status_code == 200

    def test_settings_revoke_by_account(self, client):
        t = tokens(client)
        asyncio.run(store.revoke_user("dev"))
        assert rpc(client, "tools/list", token=t["access_token"]).status_code == 401


# --- The resource server -------------------------------------------------------------------------------------


EXPECTED_WWW = (f'resource_metadata="{ORIGIN}/.well-known/oauth-protected-resource", scope="parcels.read"')


class TestResourceServer:
    def test_no_token_401_with_resource_metadata(self, client):
        r = rpc(client, "tools/list")
        assert r.status_code == 401
        assert r.headers["www-authenticate"] == f"Bearer {EXPECTED_WWW}"

    def test_cookie_without_bearer_401(self, client):
        r = rpc(client, "tools/list", cookies={"access_token": "a-site-session", "csrf_token": "x"})
        assert r.status_code == 401

    def test_bad_token_401(self, client):
        r = rpc(client, "tools/list", token="not-a-token")
        assert r.status_code == 401
        assert r.headers["www-authenticate"] == f'Bearer error="invalid_token", {EXPECTED_WWW}'

    def test_expired_token_401(self, client):
        t = tokens(client)

        async def _expire():
            await db._get_db().execute("UPDATE oauth_tokens SET expires_at = ? WHERE kind = 'access'",
                                       (int(time.time()) - 1,))
            await db._get_db().commit()
        asyncio.run(_expire())
        r = rpc(client, "tools/list", token=t["access_token"])
        assert r.status_code == 401 and "resource_metadata=" in r.headers["www-authenticate"]

    def test_token_for_another_resource_401(self, client):
        async def _issue():
            return await store.issue_new_family(user_id="dev", client_id=WEB, scope="parcels.read",
                                                resource="https://other.example/mcp")
        other = asyncio.run(_issue())
        assert rpc(client, "tools/list", token=other.access_token).status_code == 401

    def test_account_removed_from_allowlist_401(self, client, mcp_settings, monkeypatch):
        t = tokens(client)
        monkeypatch.setattr(mcp_settings, "mcp_allowed_users", "")
        assert rpc(client, "tools/list", token=t["access_token"]).status_code == 401

    def test_tools_list(self, client):
        t = tokens(client)
        r = rpc(client, "tools/list", token=t["access_token"])
        assert r.status_code == 200, r.text
        tools = {x["name"]: x for x in r.json()["result"]["tools"]}
        assert sorted(tools) == ["find_parcel", "get_code_section", "get_deep_analysis", "get_parcel_profile",
                                 "neighborhood_snapshot", "screen_parcels", "search_code"]
        for name, tool in tools.items():
            ann = tool["annotations"]
            assert ann["readOnlyHint"] is True, name
            assert ann["openWorldHint"] is (name not in ("search_code", "get_code_section")), name
            assert "destructiveHint" not in ann and "idempotentHint" not in ann
            assert tool["outputSchema"]["properties"]["schema_version"]
            assert len(tool["description"]) > 100

    def test_published_schema_takes_fields_added_later(self, client):
        """A client checks results against the tool list it fetched when it connected. A field we add in a later
        deploy must still pass that older schema (the closed schema broke every result on 2026-12-10, Item 172)."""
        import jsonschema

        t = tokens(client)
        tools = rpc(client, "tools/list", token=t["access_token"]).json()["result"]["tools"]
        for tool in tools:
            schema = tool["outputSchema"]
            assert "additionalProperties" not in json.dumps(schema), tool["name"]
            later = {"schema_version": 1, "status": "ok", "added_later": True,
                     "identity": {"status": "verified", "pin": "14313320180000", "added_later": 1},
                     "facts": [{"kind": "record", "id": "x", "value": 1, "added_later": 0.5}],
                     "warnings": [{"code": "c", "must_say": "m", "added_later": "x"}]}
            jsonschema.validate(later, schema)


class TestPhase0Aids:
    def test_size_probe_off_by_default(self, client):
        t = tokens(client)
        names = [x["name"] for x in rpc(client, "tools/list", token=t["access_token"]).json()["result"]["tools"]]
        assert "size_probe" not in names

    def test_size_probe_when_on(self, mcp_settings, store_db, monkeypatch):
        from backend import connector, main

        monkeypatch.setattr(mcp_settings, "mcp_size_probe", True)
        monkeypatch.setattr(main, "_CSRF_EXEMPT_PATHS", main._CSRF_EXEMPT_PATHS | connector.CSRF_EXEMPT_PATHS)
        a = FastAPI()
        a.add_middleware(main.CSRFMiddleware)
        connector.install(a)
        with TestClient(a, base_url=ORIGIN, follow_redirects=False) as c:
            t = tokens(c)
            r = call_tool(c, t["access_token"], "size_probe", {"chars": 50_000})
            text = r.json()["result"]["content"][0]["text"]
            assert len(text) == 50_000 and text.endswith(" END")

    def test_protocol_version_logged_once(self, client, caplog):
        from backend.connector import server

        caplog.set_level("INFO", logger="backend.connector.server")
        server._seen_clients.clear()
        for _ in range(3):
            client.post("/mcp", headers={**MCP_HEADERS, "MCP-Protocol-Version": "2025-06-18",
                                         "User-Agent": "Claude-User"}, json={})
        assert caplog.text.count("mcp client seen protocol=2025-06-18") == 1


# --- find_parcel ---------------------------------------------------------------------------------------------


def _rl(**kw):
    from backend.main import ResolvedLocation

    base = dict(lat=41.9103, lon=-87.6773, address="1601 N Milwaukee Ave", pin="14313320180000",
                confidence="authoritative", method="address_points")
    base.update(kw)
    return ResolvedLocation(**base)


@pytest.fixture
def resolution(monkeypatch):
    """Patch the Profile's resolution: three candidate lots for 1601 N Milwaukee (as on 2026-11-29)."""
    from backend import main
    from backend.retrieval.socrata import MCP_APP_TOKEN

    seen = {}

    async def fake_resolve(address, lat, lon, pin, **kw):
        seen["token"] = MCP_APP_TOKEN.get()
        return _rl(**seen.get("rl", {}))

    async def fake_candidates(address, lat, lon, pin):
        if not address:
            return None
        pins = seen.get("cands", ["14313320160000", "14313320170000", "14313320180000"])
        return asyncio.gather(asyncio.sleep(0, result=pins), asyncio.sleep(0, result=[]))

    monkeypatch.setattr(main, "_resolve_location", fake_resolve)
    monkeypatch.setattr(main, "_address_candidates", fake_candidates)
    monkeypatch.setattr(main, "_require_chicago", lambda rl: None)
    return seen


def _structured(resp) -> dict:
    assert resp.status_code == 200, resp.text
    result = resp.json()["result"]
    assert result.get("isError") in (None, False), result
    return result["structuredContent"]


class TestFindParcel:
    def test_multiple_parcels(self, client, resolution):
        t = tokens(client)
        env = _structured(call_tool(client, t["access_token"], "find_parcel", {"address": "1601 N Milwaukee Ave"}))
        assert env["status"] == "multiple" and env["identity"]["status"] == "multiple"
        assert env["identity"]["pin"] == "14313320180000" and len(env["identity"]["candidates"]) == 3
        assert any(w["code"] == "multiple_parcels" for w in env["warnings"])
        assert env["disclaimer"].startswith("A screening analysis, not a zoning determination")
        assert env["view_on_urbanlayer"] == f"{ORIGIN}/scorecard?pin=14313320180000&utm_source=mcp"
        assert {f["kind"] for f in env["facts"]} <= {"record", "code_rule", "calculation", "unknown"}
        assert all(s["url"].startswith("https://") for s in env["sources"])

    def test_verified_by_pin(self, client, resolution):
        resolution["rl"] = {"method": "pin", "address": None}
        t = tokens(client)
        env = _structured(call_tool(client, t["access_token"], "find_parcel", {"pin": "14-31-332-018-0000"}))
        assert env["status"] == "ok" and env["identity"] == {"status": "verified", "pin": "14313320180000",
                                                              "candidates": ["14313320180000"],
                                                              "multiple_parcels": False}

    def test_approximate_carries_must_say(self, client, resolution):
        resolution["rl"] = {"pin": None, "confidence": "approximate", "method": "geocode_nearest"}
        resolution["cands"] = []
        t = tokens(client)
        env = _structured(call_tool(client, t["access_token"], "find_parcel", {"address": "1 Nowhere St"}))
        assert env["status"] == "approximate" and env["identity"]["pin"] is None
        assert any(w["code"] == "approximate" and "neighboring lot" in w["must_say"] for w in env["warnings"])

    def test_not_found(self, client, monkeypatch, resolution):
        from fastapi import HTTPException

        from backend import main

        async def nope(*a, **k):
            raise HTTPException(status_code=422, detail="Could not geocode address.")
        monkeypatch.setattr(main, "_resolve_location", nope)
        t = tokens(client)
        env = _structured(call_tool(client, t["access_token"], "find_parcel", {"address": "zzz"}))
        assert env["status"] == "not_found" and env["identity"]["status"] == "not_found"

    def test_bad_input_is_tool_error(self, client, resolution):
        t = tokens(client)
        r = call_tool(client, t["access_token"], "find_parcel", {"address": "x", "pin": "14313320180000"})
        assert r.json()["result"]["isError"] is True

    def test_lapsed_plan_is_tool_error_not_401(self, client, resolution, monkeypatch):
        from backend.connector import server

        t = tokens(client)
        lapsed = AsyncMock(return_value={"id": "dev", "tier": "free"})
        monkeypatch.setattr(server, "effective_user", lapsed)
        r = call_tool(client, t["access_token"], "find_parcel", {"address": "1601 N Milwaukee Ave"})
        assert r.status_code == 200
        result = r.json()["result"]
        assert result["isError"] is True and "Pro plan has ended" in result["content"][0]["text"]

    def test_uses_mcp_socrata_token_and_no_walk_score(self, client, resolution, monkeypatch):
        from backend.retrieval.neighborhood import walkscore

        hits = []
        for name in [n for n in dir(walkscore) if n.startswith(("get_", "fetch", "walkscore"))]:
            if callable(getattr(walkscore, name)):
                monkeypatch.setattr(walkscore, name, lambda *a, _n=name, **k: hits.append(_n))
        t = tokens(client)
        _structured(call_tool(client, t["access_token"], "find_parcel", {"address": "1601 N Milwaukee Ave"}))
        assert resolution["token"] == "mcp-token" and hits == []

    def test_call_log_has_no_pin_or_address(self, client, resolution):
        t = tokens(client)
        _structured(call_tool(client, t["access_token"], "find_parcel", {"address": "1601 N Milwaukee Ave"}))

        async def _rows():
            cur = await db._get_db().execute("SELECT * FROM mcp_calls")
            return [dict(r) for r in await cur.fetchall()]
        rows = asyncio.run(_rows())
        assert len(rows) == 1 and rows[0]["tool"] == "find_parcel" and rows[0]["status"] == "multiple"
        text = json.dumps(rows)
        assert "1601" not in text and "Milwaukee" not in text and "1431332" not in text

    def test_result_under_size_cap(self, client, resolution):
        resolution["cands"] = [f"143133201{i:02d}0000"[:14] for i in range(40)]
        t = tokens(client)
        r = call_tool(client, t["access_token"], "find_parcel", {"address": "1601 N Milwaukee Ave"})
        assert len(json.dumps(r.json()["result"])) < MAX_CHARS


# --- Signed client assertions (private_key_jwt, Item 148) ---------------------------------------------------


GPT = cimd.CHATGPT
GPT_REDIRECT = "https://chatgpt.com/connector_platform_oauth_redirect"
GPT_JWKS_URI = "https://chatgpt.com/oauth/jwks.json"
GPT_DOC = {"client_id": GPT, "client_name": "ChatGPT", "redirect_uris": [GPT_REDIRECT],
           "grant_types": ["authorization_code", "refresh_token"], "token_endpoint_auth_method": "private_key_jwt",
           "token_endpoint_auth_methods_supported": ["none", "private_key_jwt"],
           "token_endpoint_auth_signing_alg": "RS256", "jwks_uri": GPT_JWKS_URI}
KID = "test-key-1"
JWT_BEARER = "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"
FIXTURE_JWKS = REPO / "backend/tests/fixtures/mcp/chatgpt_jwks_2026-11-29.json"


@functools.cache
def _rsa(n: int = 0, bits: int = 2048):
    """Test keys, made here (cached per index so the suite pays for each once)."""
    from cryptography.hazmat.primitives.asymmetric import rsa
    return rsa.generate_private_key(public_exponent=65537, key_size=bits)


@functools.cache
def _ec(n: int = 0):
    from cryptography.hazmat.primitives.asymmetric import ec
    return ec.generate_private_key(ec.SECP256R1())


def _jwk(private_key, kid: str | None = KID, alg: str | None = "RS256", **extra) -> dict:
    from jwt.algorithms import ECAlgorithm, RSAAlgorithm
    algo = ECAlgorithm if hasattr(private_key, "curve") else RSAAlgorithm
    d = json.loads(algo.to_jwk(private_key.public_key()))
    d.update({"use": "sig"})
    if kid is not None:
        d["kid"] = kid
    if alg is not None:
        d["alg"] = alg
    d.update(extra)
    return d


def _jwks(*keys: dict) -> str:
    return json.dumps({"keys": list(keys)})


def _claims(**over) -> dict:
    now = int(time.time())
    c = {"iss": GPT, "sub": GPT, "aud": f"{ORIGIN}/oauth/token", "iat": now, "exp": now + 60,
         "jti": secrets.token_urlsafe(16)}
    c.update(over)
    return {k: v for k, v in c.items() if v is not None}


def make_assertion(key=None, *, alg: str = "RS256", kid: str | None = KID, headers: dict | None = None,
                   **claims) -> str:
    import jwt as pyjwt
    h = {"kid": kid} if kid is not None else {}
    h.update(headers or {})
    return pyjwt.encode(_claims(**claims), key if key is not None else _rsa(), algorithm=alg, headers=h)


def _b64(b: bytes) -> str:
    import base64
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _forged_hs256_with_public_key() -> str:
    """The classic confusion attack: HS256 'signed' with the RSA public key's PEM as the HMAC secret."""
    import hashlib
    import hmac as _hmac

    from cryptography.hazmat.primitives import serialization
    pem = _rsa().public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    signing_input = f"{_b64(json.dumps({'alg': 'HS256', 'typ': 'JWT', 'kid': KID}).encode())}." \
                    f"{_b64(json.dumps(_claims()).encode())}"
    return f"{signing_input}.{_b64(_hmac.new(pem, signing_input.encode(), hashlib.sha256).digest())}"


def _alg_none() -> str:
    signing_input = f"{_b64(json.dumps({'alg': 'none', 'typ': 'JWT', 'kid': KID}).encode())}." \
                    f"{_b64(json.dumps(_claims()).encode())}"
    return f"{signing_input}."


@pytest_asyncio.fixture
async def gpt(mcp_settings, store_db, monkeypatch):
    """ChatGPT on the allowlist, its document cached and a key set we hold the private key for."""
    monkeypatch.setattr(mcp_settings, "mcp_client_ids", json.dumps({CC: "Claude Code", WEB: "Claude", GPT: "ChatGPT"}))
    await store.cache_client(GPT, json.dumps(GPT_DOC), 3600)
    await store.cache_jwks(GPT, _jwks(_jwk(_rsa())), 300)
    cimd.clear_jwks_limits()
    yield cimd.parse_client(GPT, json.dumps(GPT_DOC), "ChatGPT")
    cimd.clear_jwks_limits()


def gpt_form(assertion: str | None = None, *, assertion_type: str | None = JWT_BEARER, **over) -> dict:
    form = {"client_id": GPT}
    if assertion is not None:
        form.update(client_assertion=assertion, client_assertion_type=assertion_type)
    form.update(over)
    return {k: v for k, v in form.items() if v is not None}


def gpt_tokens(c: TestClient, *, with_assertion: bool = True) -> dict:
    code, verifier, _ = get_code(c, client_id=GPT, redirect_uri=GPT_REDIRECT)
    extra = gpt_form(make_assertion() if with_assertion else None)
    r = exchange(c, code, verifier, redirect_uri=GPT_REDIRECT, **extra)
    assert r.status_code == 200, r.text
    return r.json()


def gpt_refresh(c: TestClient, refresh_token: str, assertion: str | None = None):
    return c.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": refresh_token,
                                        **gpt_form(assertion)})


class TestClientAssertion:
    def test_good_assertion_on_code_and_refresh(self, client, gpt, caplog):
        caplog.set_level("INFO", logger="backend.connector.oauth")
        a = make_assertion()
        code, verifier, _ = get_code(client, client_id=GPT, redirect_uri=GPT_REDIRECT)
        r = exchange(client, code, verifier, redirect_uri=GPT_REDIRECT, **gpt_form(a))
        assert r.status_code == 200, r.text
        r = gpt_refresh(client, r.json()["refresh_token"], make_assertion())
        assert r.status_code == 200, r.text
        assert caplog.text.count("mcp token assertion=verified client=ChatGPT") == 2
        assert a not in caplog.text and a.split(".")[2] not in caplog.text  # never the assertion itself

    def test_issuer_as_audience_and_list_audience(self, client, gpt):
        for aud in (ORIGIN, ["https://other.example", f"{ORIGIN}/oauth/token"]):
            code, verifier, _ = get_code(client, client_id=GPT, redirect_uri=GPT_REDIRECT)
            r = exchange(client, code, verifier, redirect_uri=GPT_REDIRECT, **gpt_form(make_assertion(aud=aud)))
            assert r.status_code == 200, r.text

    def test_client_id_may_be_left_out(self, client, gpt):
        code, verifier, _ = get_code(client, client_id=GPT, redirect_uri=GPT_REDIRECT)
        r = exchange(client, code, verifier, redirect_uri=GPT_REDIRECT,
                     **gpt_form(make_assertion(), client_id=None), client_id=None)
        assert r.status_code == 200, r.text

    @pytest.mark.parametrize("name,build,reason", [
        ("wrong type", lambda: (make_assertion(), "urn:ietf:params:oauth:client-assertion-type:saml2-bearer"),
         "wrong_assertion_type"),
        ("alg none", lambda: (_alg_none(), JWT_BEARER), "alg_not_allowed"),
        ("HS256 with the public key", lambda: (_forged_hs256_with_public_key(), JWT_BEARER), "alg_not_allowed"),
        ("unlisted alg", lambda: (make_assertion(alg="RS512"), JWT_BEARER), "alg_not_allowed"),
        ("PS256", lambda: (make_assertion(alg="PS256"), JWT_BEARER), "alg_not_allowed"),
        ("ES256 not the declared alg", lambda: (make_assertion(_ec(), alg="ES256"), JWT_BEARER), "alg_not_declared"),
        ("bad signature", lambda: (make_assertion(_rsa(1)), JWT_BEARER), "bad_signature"),
        ("tampered payload", lambda: (_tamper(make_assertion()), JWT_BEARER), "bad_signature"),
        ("iss not the client", lambda: (make_assertion(iss="https://evil.example/c.json"), JWT_BEARER), "wrong_iss"),
        ("sub not the client", lambda: (make_assertion(sub="someone-else"), JWT_BEARER), "wrong_sub"),
        ("wrong aud", lambda: (make_assertion(aud="https://other.example/oauth/token"), JWT_BEARER), "wrong_aud"),
        ("our resource is not an aud", lambda: (make_assertion(aud=RESOURCE), JWT_BEARER), "wrong_aud"),
        ("expired", lambda: (make_assertion(exp=int(time.time()) - 120), JWT_BEARER), "expired"),
        ("exp too far ahead", lambda: (make_assertion(exp=int(time.time()) + 3600), JWT_BEARER), "exp_too_far"),
        ("not yet valid", lambda: (make_assertion(nbf=int(time.time()) + 600), JWT_BEARER), "not_yet_valid"),
        ("no jti", lambda: (make_assertion(jti=None), JWT_BEARER), "missing_jti"),
        ("no exp", lambda: (make_assertion(exp=None), JWT_BEARER), "missing_exp"),
        ("no aud", lambda: (make_assertion(aud=None), JWT_BEARER), "missing_aud"),
        ("over 8 KB", lambda: (make_assertion(pad="x" * 9000), JWT_BEARER), "too_large"),
        ("not a JWT", lambda: ("not-a-jwt", JWT_BEARER), "malformed"),
    ])
    async def test_refused(self, gpt, name, build, reason):
        a, t = build()
        with pytest.raises(assertion.AssertionRefused) as e:
            await assertion.verify(gpt, a, t)
        assert e.value.reason == reason, name

    async def test_key_in_the_token_is_never_used(self, gpt, public_dns):
        """jku / jwk / x5u / x5c point at an attacker's key: ignored, the key comes only from the key set."""
        attacker = _rsa(2)
        headers = {"jwk": _jwk(attacker), "jku": "https://evil.example/jwks.json",
                   "x5u": "https://evil.example/cert.pem", "x5c": ["MIIB"]}
        with pytest.raises(assertion.AssertionRefused) as e:
            await assertion.verify(gpt, make_assertion(attacker, headers=headers), JWT_BEARER)
        assert e.value.reason == "bad_signature"
        hosts = []

        def handler(request):
            hosts.append(request.headers["host"])
            return _doc_response(_jwks(_jwk(_rsa())).encode())
        a = make_assertion(attacker, kid="evil", headers=headers)
        with pytest.raises(assertion.AssertionRefused) as e:
            await assertion.verify(gpt, a, JWT_BEARER, transport=_transport(handler))
        assert e.value.reason == "unknown_kid"
        assert hosts == ["chatgpt.com"]  # the refetch went to the document's jwks_uri, never to jku

    async def test_replayed_jti_refused(self, gpt):
        a = make_assertion()
        await assertion.verify(gpt, a, JWT_BEARER)
        with pytest.raises(assertion.AssertionRefused) as e:
            await assertion.verify(gpt, a, JWT_BEARER)
        assert e.value.reason == "jti_replayed"
        # The same jti in a freshly signed assertion is a replay too.
        jti = "fixed-jti"
        await assertion.verify(gpt, make_assertion(jti=jti), JWT_BEARER)
        with pytest.raises(assertion.AssertionRefused):
            await assertion.verify(gpt, make_assertion(jti=jti), JWT_BEARER)

    def test_replay_over_http_refused_and_code_survives(self, client, gpt):
        a = make_assertion()
        code, verifier, _ = get_code(client, client_id=GPT, redirect_uri=GPT_REDIRECT)
        assert exchange(client, code, verifier, redirect_uri=GPT_REDIRECT, **gpt_form(a)).status_code == 200
        code, verifier, _ = get_code(client, client_id=GPT, redirect_uri=GPT_REDIRECT)
        r = exchange(client, code, verifier, redirect_uri=GPT_REDIRECT, **gpt_form(a))
        assert r.status_code == 401 and r.json()["error"] == "invalid_client"
        # Client authentication is checked before the code is consumed: a refused request burns nothing.
        r = exchange(client, code, verifier, redirect_uri=GPT_REDIRECT, **gpt_form(make_assertion()))
        assert r.status_code == 200, r.text

    async def test_jti_survives_a_restart(self, gpt, tmp_path):
        a = make_assertion()
        await assertion.verify(gpt, a, JWT_BEARER)
        await db.close_db()
        settings = MagicMock()
        settings.db_path = str(tmp_path / "test.db")
        settings.upload_dir = tmp_path / "uploads"
        settings.report_store_dir = tmp_path / "reports"
        with patch("backend.db.get_settings", return_value=settings):
            await db.init_db()
        with pytest.raises(assertion.AssertionRefused) as e:
            await assertion.verify(gpt, a, JWT_BEARER)
        assert e.value.reason == "jti_replayed"

    async def test_es256_key(self, gpt, store_db):
        doc = {**GPT_DOC, "token_endpoint_auth_signing_alg": "ES256"}
        client = cimd.parse_client(GPT, json.dumps(doc), "ChatGPT")
        await store.cache_jwks(GPT, _jwks(_jwk(_rsa()), _jwk(_ec(), kid="ec-1", alg="ES256")), 300)
        await assertion.verify(client, make_assertion(_ec(), alg="ES256", kid="ec-1"), JWT_BEARER)
        # The key type must match the algorithm: an ES256 header naming the RSA key's kid finds no key.
        with pytest.raises(assertion.AssertionRefused) as e:
            await assertion.verify(client, make_assertion(_ec(), alg="ES256", kid=KID), JWT_BEARER)
        assert e.value.reason == "unknown_kid"

    async def test_key_alg_must_match_header(self, gpt):
        # The set's only key says it is for RS512, so an RS256 assertion can't use it.
        await store.cache_jwks(GPT, _jwks(_jwk(_rsa(), alg="RS512")), 300)
        with pytest.raises(assertion.AssertionRefused) as e:
            await assertion.verify(gpt, make_assertion(), JWT_BEARER)
        assert e.value.reason == "unknown_kid"

    async def test_unknown_kid_refetches_once_then_limited(self, gpt, public_dns):
        fetches = []
        rotated = _jwks(_jwk(_rsa(), kid=KID), _jwk(_rsa(1), kid="rotated"))

        def handler(request):
            fetches.append(str(request.url))
            return _doc_response(rotated.encode(), headers={"content-type": "application/json",
                                                            "cache-control": "public, max-age=300"})
        t = _transport(handler)
        # A rotation: the new kid is fetched once and verifies.
        await assertion.verify(gpt, make_assertion(_rsa(1), kid="rotated"), JWT_BEARER, transport=t)
        assert len(fetches) == 1 and fetches[0].endswith("/oauth/jwks.json")
        # Made-up kids within the minute: no more fetches, refused.
        for i in range(5):
            with pytest.raises(assertion.AssertionRefused) as e:
                await assertion.verify(gpt, make_assertion(_rsa(2), kid=f"made-up-{i}"), JWT_BEARER, transport=t)
            assert e.value.reason == "unknown_kid"
        assert len(fetches) == 1
        # A minute later one more refetch is allowed.
        cimd._last_refetch[GPT] -= cimd.JWKS_REFETCH_INTERVAL_S + 1
        with pytest.raises(assertion.AssertionRefused):
            await assertion.verify(gpt, make_assertion(_rsa(2), kid="made-up-x"), JWT_BEARER, transport=t)
        assert len(fetches) == 2

    async def test_expired_cache_refetched(self, gpt, public_dns):
        await _age_jwks(seconds=400)
        fetches = []

        def handler(request):
            fetches.append(1)
            return _doc_response(_jwks(_jwk(_rsa())).encode())
        await assertion.verify(gpt, make_assertion(), JWT_BEARER, transport=_transport(handler))
        assert fetches == [1]

    async def test_fail_closed_without_keys(self, gpt, public_dns, caplog):
        await db._get_db().execute("DELETE FROM oauth_jwks_cache")
        await db._get_db().commit()
        down = _transport(lambda r: httpx.Response(503))
        with pytest.raises(assertion.AssertionRefused) as e:
            await assertion.verify(gpt, make_assertion(), JWT_BEARER, transport=down)
        assert e.value.reason.startswith("jwks_unavailable")
        # And a second try within the minute doesn't even fetch.
        with pytest.raises(assertion.AssertionRefused) as e:
            await assertion.verify(gpt, make_assertion(), JWT_BEARER, transport=down)
        assert e.value.reason == "jwks_unavailable:jwks_retry_wait"

    async def test_last_good_keys_for_24h(self, gpt, public_dns, caplog):
        down = _transport(lambda r: httpx.Response(503))
        await _age_jwks(seconds=2 * 3600)  # stale, but fetched 2 h ago: still a fallback
        await assertion.verify(gpt, make_assertion(), JWT_BEARER, transport=down)
        assert "using the last good set" in caplog.text
        cimd.clear_jwks_limits()
        await _age_jwks(seconds=25 * 3600)  # older than a day: refused
        with pytest.raises(assertion.AssertionRefused) as e:
            await assertion.verify(gpt, make_assertion(), JWT_BEARER, transport=down)
        assert e.value.reason.startswith("jwks_unavailable")

    def test_fail_closed_over_http(self, client, gpt, monkeypatch, caplog):
        caplog.set_level("INFO", logger="backend.connector.oauth")

        async def _down(*a, **k):
            raise cimd.ClientRejected("status_503")
        asyncio.run(_clear_jwks())
        monkeypatch.setattr(cimd, "_fetch", _down)
        code, verifier, _ = get_code(client, client_id=GPT, redirect_uri=GPT_REDIRECT)
        r = exchange(client, code, verifier, redirect_uri=GPT_REDIRECT, **gpt_form(make_assertion()))
        assert r.status_code == 401 and r.json()["error"] == "invalid_client"
        assert "mcp token assertion=refused client=ChatGPT reason=jwks_unavailable:status_503" in caplog.text

    def test_family_with_assertion_needs_one_on_refresh(self, client, gpt):
        t = gpt_tokens(client)
        r = gpt_refresh(client, t["refresh_token"])  # no assertion
        assert r.status_code == 401 and r.json()["error"] == "invalid_client"
        # Refused without rotating or revoking: the right client still refreshes with that token.
        r = gpt_refresh(client, t["refresh_token"], make_assertion())
        assert r.status_code == 200, r.text
        r = gpt_refresh(client, r.json()["refresh_token"])
        assert r.status_code == 401

    def test_family_without_assertion_moves_up_never_back(self, client, gpt):
        t = gpt_tokens(client, with_assertion=False)
        r = gpt_refresh(client, t["refresh_token"], make_assertion())
        assert r.status_code == 200, r.text
        assert gpt_refresh(client, r.json()["refresh_token"]).status_code == 401

    def test_absent_assertion_allowed_and_logged_when_not_required(self, client, gpt, caplog):
        caplog.set_level("INFO", logger="backend.connector.oauth")
        t = gpt_tokens(client, with_assertion=False)
        assert gpt_refresh(client, t["refresh_token"]).status_code == 200
        assert "mcp token assertion=absent client=ChatGPT reason=declares_private_key_jwt" in caplog.text

    def test_required_refuses_absent_and_code_needs_its_assertion(self, client, gpt, mcp_settings, monkeypatch,
                                                                  caplog):
        caplog.set_level("INFO", logger="backend.connector.oauth")
        monkeypatch.setattr(mcp_settings, "mcp_require_client_auth", True)
        code, verifier, _ = get_code(client, client_id=GPT, redirect_uri=GPT_REDIRECT)
        r = exchange(client, code, verifier, redirect_uri=GPT_REDIRECT, client_id=GPT)
        assert r.status_code == 401 and r.json()["error"] == "invalid_client"
        assert "assertion=refused client=ChatGPT reason=absent_required" in caplog.text
        r = exchange(client, code, verifier, redirect_uri=GPT_REDIRECT, **gpt_form(make_assertion()))
        assert r.status_code == 200, r.text
        # Public clients (Claude) are untouched by the switch.
        assert tokens(client)["access_token"]

    def test_public_client_sending_an_assertion_refused(self, client, gpt):
        code, verifier, _ = get_code(client)
        r = exchange(client, code, verifier, client_assertion=make_assertion(iss=WEB, sub=WEB),
                     client_assertion_type=JWT_BEARER)
        assert r.status_code == 401 and r.json()["error"] == "invalid_client"

    def test_public_client_logged_absent(self, client, gpt, caplog):
        caplog.set_level("INFO", logger="backend.connector.oauth")
        tokens(client)
        assert "mcp token assertion=absent client=Claude" in caplog.text

    def test_revoke_verifies_a_sent_assertion_never_requires_one(self, client, gpt, mcp_settings, monkeypatch):
        monkeypatch.setattr(mcp_settings, "mcp_require_client_auth", True)
        t = gpt_tokens(client)
        r = client.post("/oauth/revoke", data={"token": t["refresh_token"],
                                               **gpt_form(make_assertion(aud="https://other.example"))})
        assert r.status_code == 401 and r.json()["error"] == "invalid_client"
        assert rpc(client, "tools/list", token=t["access_token"]).status_code == 200  # not revoked
        r = client.post("/oauth/revoke", data={"token": t["refresh_token"], **gpt_form(make_assertion())})
        assert r.status_code == 200
        assert rpc(client, "tools/list", token=t["access_token"]).status_code == 401
        t = gpt_tokens(client)
        assert client.post("/oauth/revoke", data={"token": t["refresh_token"], "client_id": GPT}).status_code == 200
        assert rpc(client, "tools/list", token=t["access_token"]).status_code == 401


async def _age_jwks(*, seconds: int) -> None:
    now = int(time.time())
    await db._get_db().execute("UPDATE oauth_jwks_cache SET fetched_at = ?, expires_at = ?",
                               (now - seconds, now - seconds + 300))
    await db._get_db().commit()


async def _clear_jwks() -> None:
    await db._get_db().execute("DELETE FROM oauth_jwks_cache")
    await db._get_db().commit()


def _tamper(token: str) -> str:
    import base64
    h, p, sig = token.split(".")
    claims = json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))
    claims["exp"] = claims["exp"] + 1
    return f"{h}.{_b64(json.dumps(claims).encode())}.{sig}"


class TestClientKeySet:
    def test_recorded_chatgpt_key_set_parses(self):
        keys = cimd.parse_jwks(FIXTURE_JWKS.read_text())
        assert len(keys) == 1
        k = keys[0]
        assert k.kid == "cimd-20260428030119" and k.kty == "RSA" and k.alg == "RS256" and k.key.key_size == 2048

    def test_recorded_chatgpt_document_shape(self):
        client = cimd.parse_client(GPT, json.dumps(GPT_DOC), "ChatGPT")
        assert client.auth_method == "private_key_jwt" and client.signing_alg == "RS256"
        assert cimd.jwks_uri_allowed(client)

    @pytest.mark.parametrize("entry", [
        {"use": "enc"}, {"kty": "oct", "k": "c2VjcmV0"}, {"crv": "P-384"},
    ])
    def test_unusable_keys_skipped(self, entry):
        base = _jwk(_ec(), kid="ec", alg=None) if "crv" in entry else _jwk(_rsa())
        with pytest.raises(cimd.ClientRejected) as e:
            cimd.parse_jwks(_jwks({**base, **entry}))
        assert e.value.reason == "jwks_no_usable_key"

    def test_small_rsa_key_refused(self):
        with pytest.raises(cimd.ClientRejected) as e:
            cimd.parse_jwks(_jwks(_jwk(_rsa(9, 1024))))
        assert e.value.reason == "jwks_no_usable_key"
        # A usable key beside it still parses, alone.
        keys = cimd.parse_jwks(_jwks(_jwk(_rsa(9, 1024), kid="small"), _jwk(_rsa())))
        assert [k.kid for k in keys] == [KID]

    def test_private_key_material_skipped(self):
        from jwt.algorithms import RSAAlgorithm
        private = json.loads(RSAAlgorithm.to_jwk(_rsa()))
        with pytest.raises(cimd.ClientRejected):
            cimd.parse_jwks(_jwks({**private, "kid": KID}))

    @pytest.mark.parametrize("uri", ["https://evil.example/jwks.json", "http://chatgpt.com/oauth/jwks.json",
                                     "https://chatgpt.com:8443/oauth/jwks.json", "https://sub.chatgpt.com/jwks.json",
                                     None])
    async def test_jwks_uri_off_the_client_host_refused(self, gpt, uri):
        await _clear_jwks()
        doc = {**GPT_DOC, "jwks_uri": uri} if uri else {k: v for k, v in GPT_DOC.items() if k != "jwks_uri"}
        client = cimd.parse_client(GPT, json.dumps(doc), "ChatGPT")
        with pytest.raises(cimd.ClientRejected) as e:
            await cimd.get_jwks(client, kid=KID, transport=_transport(lambda r: pytest.fail("fetched")))
        assert e.value.reason == "jwks_uri_not_allowed"

    async def test_redirect_refused(self, gpt, public_dns):
        await _clear_jwks()
        t = _transport(lambda r: httpx.Response(302, headers={"location": "https://evil.example/jwks.json"}))
        with pytest.raises(cimd.ClientRejected) as e:
            await cimd.get_jwks(gpt, kid=KID, transport=t)
        assert e.value.reason == "redirect"

    async def test_oversized_refused(self, gpt, public_dns):
        await _clear_jwks()
        big = json.dumps({"keys": [_jwk(_rsa())], "pad": "x" * (40 * 1024)}).encode()
        with pytest.raises(cimd.ClientRejected) as e:
            await cimd.get_jwks(gpt, kid=KID, transport=_transport(lambda r: httpx.Response(200, content=big)))
        assert e.value.reason == "too_large"

    async def test_private_address_refused(self, gpt, monkeypatch):
        await _clear_jwks()

        async def fake_getaddrinfo(host, port, type=0):
            return [(2, 1, 6, "", ("10.0.0.5", port))]
        monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", fake_getaddrinfo)
        with pytest.raises(cimd.ClientRejected) as e:
            await cimd.get_jwks(gpt, kid=KID, transport=_transport(lambda r: _doc_response({"keys": []})))
        assert e.value.reason == "non_public_address"

    async def test_fetch_pinned_and_cached_by_cache_control(self, gpt, public_dns):
        await _clear_jwks()
        seen = {}

        def handler(request):
            seen.update(url=str(request.url), host=request.headers["host"], sni=request.extensions.get("sni_hostname"))
            return _doc_response(FIXTURE_JWKS.read_bytes(), headers={"content-type": "application/json",
                                                                     "cache-control": "public, max-age=300"})
        keys = await cimd.get_jwks(gpt, kid="cimd-20260428030119", transport=_transport(handler))
        assert keys[0].kid == "cimd-20260428030119"
        assert seen["url"] == "https://160.79.104.10/oauth/jwks.json" and seen["host"] == "chatgpt.com"
        assert seen["sni"] == "chatgpt.com"
        row = await store.cached_jwks(GPT)
        assert row["expires_at"] - row["fetched_at"] == 300


class TestSchemaV25:
    async def test_tables_and_column(self, store_db):
        conn = db._get_db()
        cur = await conn.execute("SELECT version FROM schema_version")
        assert (await cur.fetchone())[0] >= 25
        cur = await conn.execute("PRAGMA table_info(oauth_tokens)")
        assert "auth_method" in {r[1] for r in await cur.fetchall()}
        for table in ("oauth_assertion_jti", "oauth_jwks_cache"):
            cur = await conn.execute("SELECT name FROM sqlite_master WHERE name = ?", (table,))
            assert await cur.fetchone(), table

    async def test_v24_rows_upgrade_as_public_and_migration_is_idempotent(self, tmp_path):
        import aiosqlite
        conn = await aiosqlite.connect(str(tmp_path / "v24.db"))
        try:
            await db._migrate_v24(conn)
            await conn.execute(
                "INSERT INTO oauth_tokens (token_hash, kind, family, user_id, client_id, scope, resource, created_at,"
                " expires_at) VALUES ('h', 'refresh', 'f', 'u', 'c', 's', 'r', 0, 1)")
            await db._migrate_v25(conn)
            await db._migrate_v25(conn)
            cur = await conn.execute("SELECT auth_method FROM oauth_tokens")
            assert (await cur.fetchone())[0] == "none"
        finally:
            await conn.close()


# --- Account deletion ----------------------------------------------------------------------------------------


class TestAccountDeletion:
    async def test_no_rows_left(self, mcp_settings, store_db):
        conn = db._get_db()
        await conn.execute("INSERT INTO users (id, email, name, tier, created_at, updated_at) VALUES ('u1', "
                           "'a@x.test', 'A', 'free', 0, 0)")
        await conn.commit()
        await store.issue_new_family(user_id="u1", client_id=WEB, scope="parcels.read", resource=RESOURCE)
        await store.save_code(user_id="u1", client_id=WEB, redirect_uri=WEB_REDIRECT, code_challenge="c" * 43,
                              scope="parcels.read", resource=RESOURCE)
        await store.log_call(user_id="u1", client_id=WEB, tool="find_parcel", status="ok", ms=5)
        await db.delete_user_account("u1")
        for table in ("oauth_tokens", "oauth_codes", "mcp_calls"):
            cur = await conn.execute(f"SELECT COUNT(*) FROM {table} WHERE user_id = 'u1'")
            assert (await cur.fetchone())[0] == 0, table


# --- Resource normalization ----------------------------------------------------------------------------------


class TestResource:
    @pytest.mark.parametrize("value,ok", [
        (RESOURCE, True), ("HTTPS://URBANLAYER.TEST/mcp", True), (f"{RESOURCE}/", True),
        ("https://urbanlayer.test:443/mcp", True), ("https://urbanlayer.test/mcp?x=1", False),
        ("https://urbanlayer.test/MCP", False), ("https://other.test/mcp", False), ("", False), (None, False),
        ("https://user@urbanlayer.test/mcp", False),
    ])
    def test_is_our_resource(self, mcp_settings, value, ok):
        assert config.is_our_resource(value) is ok


# --- Boot, flag off and on -----------------------------------------------------------------------------------


def _boot(env_extra: dict, code: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONPATH": str(REPO), **env_extra}
    return subprocess.run([sys.executable, "-c", code], cwd=REPO, env=env, capture_output=True, text=True,
                          timeout=180)


_PROBE = """
import sys, json
from fastapi.testclient import TestClient
import backend.main as m
c = TestClient(m.app)
paths = ["/mcp", "/oauth/token", "/oauth/revoke", "/oauth/authorize", "/.well-known/oauth-authorization-server",
         "/.well-known/oauth-protected-resource"]
codes = {p: (c.post(p).status_code if p in ("/mcp", "/oauth/token", "/oauth/revoke") else c.get(p).status_code)
         for p in paths}
print(json.dumps({"mcp_imported": "mcp" in sys.modules, "codes": codes}))
"""


class TestBoot:
    def test_flag_off_routes_404_and_sdk_not_imported(self):
        r = _boot({"MCP_ENABLED": "false"}, _PROBE)
        assert r.returncode == 0, r.stderr[-2000:]
        out = json.loads(r.stdout.strip().splitlines()[-1])
        assert out["mcp_imported"] is False
        assert set(out["codes"].values()) == {404}, out

    def test_flag_on_routes_exist(self):
        r = _boot({"MCP_ENABLED": "true", "MCP_PUBLIC_URL": ORIGIN}, _PROBE)
        assert r.returncode == 0, r.stderr[-2000:]
        out = json.loads(r.stdout.strip().splitlines()[-1])
        assert out["mcp_imported"] is True
        assert out["codes"]["/.well-known/oauth-authorization-server"] == 200
        assert out["codes"]["/oauth/token"] == 400  # not a 404, and not CSRF's 403
        assert out["codes"]["/oauth/revoke"] == 400
        assert out["codes"]["/oauth/authorize"] == 400  # no client: an error page
        assert out["codes"]["/mcp"] in (401, 500)  # 500 only because this probe doesn't run the lifespan


def test_parked_sign_ins_are_capped_oldest_first(monkeypatch):
    """Many networks starting sign-ins they never finish can't grow memory without end (Item 177)."""
    from backend.connector import config as mcp_config
    from backend.connector import oauth

    oauth.clear_limits()
    monkeypatch.setattr(mcp_config, "PENDING_MAX", 3)
    rids = [oauth._park({"client_name": f"c{i}"}) for i in range(5)]
    assert len(oauth._pending) == 3
    assert oauth._parked(rids[0]) is None and oauth._parked(rids[1]) is None  # the oldest went
    assert oauth._parked(rids[4])["client_name"] == "c4"  # the newest is kept
    oauth.clear_limits()
