"""The MCP connector, Phase 0 (PRD §7, §11; decision Items 139, 141+): the authorization server, the restricted
Client ID Metadata Document fetch, the token store, the /mcp resource server and find_parcel.

Every network call is mocked: client documents come from the cache table or an httpx MockTransport, and parcel
resolution is patched. No model, no Walk Score, no Socrata.
"""

from __future__ import annotations

import asyncio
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
from backend.connector import cimd, config, oauth, store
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
        assert body["token_endpoint_auth_methods_supported"] == ["none"]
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

    def test_chatgpt_private_key_jwt_document_accepted_as_public(self):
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
        # As written in §7: one wins, the other counts as reuse, which revokes the family (the winner's too).
        assert sum(isinstance(r, store.RefreshRefused) and r.reuse for r in results) == 1
        winner = next(r for r in results if isinstance(r, store.IssuedTokens))
        assert await store.access_token_row(winner.access_token) is None
        assert "refresh_reuse" in caplog.text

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
        tools = r.json()["result"]["tools"]
        assert [x["name"] for x in tools] == ["find_parcel"]
        tool = tools[0]
        assert tool["annotations"]["readOnlyHint"] is True and tool["annotations"]["openWorldHint"] is True
        assert "destructiveHint" not in tool["annotations"] and "idempotentHint" not in tool["annotations"]
        assert tool["outputSchema"]["properties"]["schema_version"]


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
