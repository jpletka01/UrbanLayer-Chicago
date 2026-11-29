# Plan: verify ChatGPT's signed client assertion (`private_key_jwt`) (2026-11-29)

Status: **built 2026-11-29** (Steps and Amendments; `backend/connector/assertion.py`, schema v25), dark behind `MCP_ENABLED`, the requirement off (`MCP_REQUIRE_CLIENT_AUTH`). Decision Item 148, which supersedes Item 143. What's left is Jack's: the Phase 0 ChatGPT connect, then the switch (`phase0-checklist.md` §4).

## What this is, and what it isn't

This is not a change to how people sign in to UrbanLayer. The site's sign-in (Google, Apple, Microsoft ID tokens,
our own session JWT) already uses JSON web tokens and stays as it is.

This is how ChatGPT proves to `/oauth/token` that it is ChatGPT. Its client document
(`https://chatgpt.com/oauth/client.json`, fetched 2026-11-29) says:

- `token_endpoint_auth_method: private_key_jwt`
- `token_endpoint_auth_methods_supported: ["none", "private_key_jwt"]`
- `token_endpoint_auth_signing_alg: RS256`
- `jwks_uri: https://chatgpt.com/oauth/jwks.json`

With `private_key_jwt`, ChatGPT signs a short-lived JWT with its private key and sends it on every token request
(`client_assertion`). We check the signature against the public keys at its `jwks_uri` (RFC 7523 §2.2,
OpenID Connect Core §9). Today (Item 143) we log that assertion and don't check it. The connection is still bound
by PKCE and an exact redirect to chatgpt.com, so this adds proof that only ChatGPT can redeem a code or refresh
token, not a fix for an open hole.

## Size: about one day, not a lot

Most of the hard parts exist already:

- **PyJWT[crypto]** is already a production dependency (`identity/tokens.py` verifies RS256/ES256 ID tokens).
- **The restricted fetch** (`cimd.py`: public addresses only, pinned IP + SNI, no redirects, 5 s, 32 KB, cache
  capped at 24 h) fetches the key set the same way it fetches the client document.
- **The token endpoint** has one place where the assertion arrives (`oauth.py`, `token()`).

New code is roughly 150 lines plus tests.

## Steps

1. **Fetch the key set** (`cimd.py`).
   - `fetch_jwks(doc)`: only from the document's `jwks_uri`, and only when its host is the client_id's host
     (chatgpt.com). The same restricted fetch, the same size and time limits.
   - Cache per client in `oauth_client_cache` beside the document (respecting Cache-Control, ≤ 24 h).
   - An unknown `kid` refetches once, at most once a minute per client (a key rotation works; a flood of made-up
     `kid`s doesn't turn into a flood of fetches).
   - Parse with `jwt.PyJWKSet`; keep RSA and EC keys only.
2. **Verify the assertion** (new `connector/assertion.py`).
   - `client_assertion_type` must be `urn:ietf:params:oauth:client-assertion-type:jwt-bearer`.
   - Algorithm from an allowlist (`RS256`, `ES256`, and the document's `token_endpoint_auth_signing_alg` must be in
     it). Never `none`, never HS*: the key type must match the algorithm, so a public key can't be used as an HMAC
     secret.
   - `iss` = `sub` = the client_id.
   - `aud` contains our issuer or our token endpoint URL (RFC 7523 allows the endpoint; RFC 9700 recommends the
     issuer; accept either, nothing else).
   - `exp` required and at most 5 minutes ahead; `iat`, `nbf` honored with 30 s leeway.
   - `jti` required and single use until `exp`: a small `oauth_assertion_jti` table (schema v25), insert-or-fail,
     pruned on use. The database, not memory, so a restart doesn't reopen a replay window.
3. **Apply it at `/oauth/token`** (`oauth.py`).
   - Client declares `private_key_jwt` and sends an assertion: verify it; a failure is `invalid_client` (401), with a
     log line giving the reason (never the assertion itself).
   - The client's choice is remembered on the token family (`oauth_tokens.auth_method`, same migration). A family
     started with an assertion requires one on every refresh, so a stolen refresh token alone is useless.
   - Client declares `private_key_jwt` and sends none: refused once `MCP_REQUIRE_CLIENT_AUTH` is on. Off by default
     until the Phase 0 log shows what ChatGPT actually sends (it also lists `none` as supported).
   - Any other client sending an assertion: `invalid_client`.
4. **Advertise it**: authorization-server metadata gets `token_endpoint_auth_methods_supported: ["none",
   "private_key_jwt"]` and `token_endpoint_auth_signing_alg_values_supported: ["RS256", "ES256"]`.
5. **Tests** (`test_mcp_connector.py`, keys made in the test, no network):
   - A good assertion works on the code and on the refresh.
   - Refused: wrong type; `alg: none`; HS256 signed with the public key; an unlisted algorithm; a bad signature;
     `iss` or `sub` not the client; a wrong `aud`; expired; `exp` too far ahead; no `jti`; a replayed `jti`.
   - An unknown `kid` refetches once, then refuses; the refetch limit holds.
   - The key set: a `jwks_uri` on another host, a redirect, an oversized answer, a private address, all refused.
   - A family started with an assertion refuses a refresh without one.
   - With `MCP_REQUIRE_CLIENT_AUTH` off, a missing assertion still works (today's behavior) and is logged.
6. **Docs**: Item 148 (built), Item 143 marked superseded, PRD §7, `backend/CLAUDE.md` row.

## Amendments (2026-11-29, second pass)

What ChatGPT publishes today (`https://chatgpt.com/oauth/jwks.json`, fetched 2026-11-29): one RSA 2048-bit key,
`alg: RS256`, `use: sig`, `kid: cimd-20260428030119`, 450 bytes, `Cache-Control: public, max-age=300`. The
document itself is the same. These change the steps above:

1. **Keys come only from the key set, never from the token.** Ignore `jku`, `jwk`, `x5u` and `x5c` headers in the
   assertion (attacker-chosen keys are the classic JWT forgery). Select the key by `kid` from the fetched set, and
   only keys with `use: sig` (or no `use`) and an `alg` that matches the header.
2. **Size limits before parsing:** an assertion over 8 KB is refused unread; RSA keys under 2048 bits are refused.
3. **Fail closed.** An assertion we can't check because the key set didn't answer is `invalid_client`, logged as
   `mcp client_assertion unverified reason=jwks_unavailable`, never accepted on trust. Today's 5-minute cache
   (ChatGPT's `max-age=300`) means a key-set outage reaches token requests within minutes; keep the last good key
   set for up to 24 h as a fallback when a refresh fails (a stale key still verifies, a new `kid` waits for the
   fetch).
4. **No downgrade.** A family that ever used an assertion requires one on every later refresh (step 3 above). A
   family that started without one may move to one; never back.
5. **`/oauth/revoke` too.** RFC 7009 has confidential clients authenticate there. Verify an assertion if one is
   sent (a bad one is `invalid_client`); don't require one, because revoking is harmless and must keep working.
6. **The code is bound to the method.** The authorization code is redeemed by the same client_id it was issued to
   (already true); add a test that a code issued to ChatGPT can't be redeemed without its assertion once the
   requirement is on.
7. **Record the real key set as a test fixture** (`tests/fixtures/mcp/chatgpt_jwks_2026-11-29.json`) so a format
   change on OpenAI's side shows up as a parsing test, not a production refusal.
8. **Measure before requiring.** Each token request logs one of `assertion=verified|absent|refused` with the
   client name. `MCP_REQUIRE_CLIENT_AUTH` turns on only after a real ChatGPT connect plus one refresh log `verified`.
9. **The `jti` store needs no new table if we prefer:** one worker serves production, so an in-memory set with
   expiry would work. The plan keeps SQLite (a restart or deploy mustn't reopen a replay window inside the
   5-minute `exp`), and the same v25 migration adds `oauth_tokens.auth_method`.

## Order

1. Jack runs the Phase 0 ChatGPT steps in `phase0-checklist.md` first. The log line
   `mcp token request carries a client_assertion (type ...)` says whether ChatGPT sends one.
   - It does: build this, then turn `MCP_REQUIRE_CLIENT_AUTH` on.
   - It doesn't (it falls back to `none` because we advertise only `none`): build it anyway, advertise
     `private_key_jwt`, and check that ChatGPT switches to it before turning the requirement on.
2. One branch, one PR, built in its own fresh session (not the planning session, to keep token use down). Dark like the rest of the connector.

## Out of scope

- The `jwt-bearer` grant (`urn:ietf:params:oauth:grant-type:jwt-bearer`) ChatGPT lists. Nothing in the PRD needs it.
- `client_secret_*` methods and Dynamic Client Registration (still refused, Item 139).
- Any change to the site's own sign-in.
