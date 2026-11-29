# MCP connector: Pro users connect their own Claude or ChatGPT (2026-11)

## Item 139: the connector's product and security design, before any code (2026-11-29)

- **Status:** decided on paper, nothing built. Spec: `claude-context/plans/2026-11-29_mcp-connector/prd.md`.
- **What happened:**
  - Jack asked for a PRD for an MCP server that lets paid users connect Claude or ChatGPT.
  - Claude drafted a plan and red-teamed it. Codex then reviewed that red team.
  - Claude checked Codex's points against the MCP 2026-07-28 spec, the Python SDK docs, OpenAI's and Anthropic's connector docs, and the Socrata and Walk Score terms (all fetched 2026-11-29).
  - Codex was right on four points: CIMD needs a metadata fetch; don't use the SDK's built-in auth server; the refresh grace period was badly justified; and the tool annotations were wrong.
  - Jack answered the business questions the same day.
- **Decisions:**
  1. **Pro only.** The redesign vision had framed connecting your own AI as a way past the chat limit; Jack chose Pro only.
     - **Rollout:** to Jack alone, behind `MCP_ENABLED` and a user allowlist.
     - **Release:** no general release until Stripe is live. Voucher testers are a later decision.
  2. **Claude is the launch client.**
     - **Evidence:** OpenAI's help center gives full custom MCP to Business and Enterprise/Edu only, gives Pro "read/fetch", and doesn't mention Plus. Jack's own account is Plus.
     - **ChatGPT:** Phase 0 tries Plus anyway; the PRD promises nothing for ChatGPT.
  3. **Five read-only tools:** `find_parcel`, `screen_parcels` (up to 10 addresses, the first-screen path), `get_parcel_profile` (compact sections), `search_code`, `get_code_section`. No model calls; every path was traced.
     - **Deferred:** Discovery until its free-tier leak is fixed. Deep analysis and neighborhood tools go to Phase 2.
  4. **One result envelope.** Facts are labeled record, code rule, calculation or unknown, each with exact sources, a `must_say` line for each warning, the code's current-through date, and the disclaimer.
     - **Why:** our 40 prompt rules don't travel to an outside model.
     - **Size:** results are capped at 16k characters by default. The full Profile is 102 KB.
  5. **Auth.**
     - **Split:** the SDK is the resource server, with our own `TokenVerifier` and `validate_token_resource=True`. The authorization server is our own routes on a maintained OAuth library; Authlib is the leading candidate, subject to a one-day spike.
     - **Client registration:** CIMD only, with fetching restricted to allowlisted client_id URLs (no redirects, private IPs rejected, size and time caps, exact `client_id` and redirect checks). No DCR.
     - **Tokens:** opaque and hashed. Refresh tokens rotate strictly; any reuse revokes the family, with no grace window at launch.
     - **Responses:** `iss` on every authorization response, including errors.
     - **Lapsed plan:** a tool error, never a 401 or 403.
  6. **Annotations per tool.** `readOnlyHint: true` on all five. `destructiveHint` and `idempotentHint` are omitted, because the spec says they mean nothing on a read-only tool. `openWorldHint` is false for the code tools and true for the parcel tools.
  7. **Limits.**
     - Units: lookup, screened row and code call 1; warm Profile 1; cold Profile 5.
     - Per user: 3 calls at once, 30 a minute, 300 units a day, 3,000 a month.
     - Per user, per day: 60 distinct full Profiles and 200 screened addresses.
     - Globally: 4 cold MCP builds at once.
  8. **Data.**
     - MCP never calls Walk Score. Its terms forbid caching, redistribution and bulk access.
     - MCP traffic gets its own Socrata app token, separate from the site's.
     - Telemetry stores no plaintext PINs, addresses or queries.
  9. **The site's 48 h Walk Score cache** conflicts with Walk Score's no-caching term. Jack approved fixing it in its own PR.
- **Alternatives considered:**
  - *Free accounts with caps, as a way for new people to find us.* Rejected by Jack: Pro only.
  - *Auth through a vendor* (WorkOS AuthKit, Stytch, Descope). Not chosen: a new vendor and its sign-in in the flow; revisit if the spike fails.
  - *The SDK's embedded `auth_server_provider`.* Rejected: its docs say new servers should not use it.
  - *CIMD by pinning client ids and redirect URIs in code, with no fetch.* Rejected: the spec requires checking redirect URIs against the fetched document, so this isn't CIMD.
  - *DCR.* Rejected: deprecated as of 2026-07-28, and it opens an endpoint anyone can register with.
  - *Pre-registration.* Rejected: Claude users would have to type in a client ID, and Anthropic-held credentials only work for directory listings.
  - *JWT access tokens.* Rejected: revocation and key rotation are harder, and every call queries SQLite for Pro anyway.
  - *A 60 s refresh grace window.* Rejected for now. The original reason confused Claude's 30 s response limit with a reuse window. To be revisited with reuse data.
  - *Ten tools at launch, including Discovery.* Rejected: Discovery is the easiest scraping path, and its free tier already leaks.
  - *Client certificates as client identity.* Deferred: Cloudflare terminates TLS before our server sees them.
- **Evidence:**
  - The live `/api/scorecard` for 1601 N Milwaukee (2026-11-29): 102 KB, three candidate PINs, B3-2, code current through 2026-06-17 with 10 Title 17 amendments since.
  - `backend/prompts.py` (40 rules, 46 KB).
  - No rate limit on `/api/scorecard`, `/first` or `/api/profile/*`.
  - `discovery/api.py` (uncapped pins and parcel routes, no offset cap).
  - `walkscore.py:19` (48 h cache).
  - `db.py` (migrations run only for `version < N`, so rolling back to an older image is safe).
- **Revisit if:**
  - Phase 0 shows a client can't use CIMD as described, or ChatGPT uses callback-ID client ids.
  - The Authlib spike fails.
  - Refresh-reuse logs show benign retries.
  - ChatGPT Plus turns out to work.
  - Stripe goes live, which reopens the cohort question.

## Item 141: no OAuth library; our own authorization server, the `mcp` SDK as the resource server only (2026-11-29)

- **Status:** merged dark (PR #286, `900044b`, 2026-11-29; `MCP_ENABLED` off). Spike findings: PRD §7, "The library spike".
- **Decision:** the authorization server is ours (`backend/connector/oauth.py`, `store.py`, `cimd.py`). The `mcp` SDK (pinned `>=2.3,<3`) serves `/mcp` with our `TokenVerifier` and `validate_token_resource=True`. Its `auth_server_provider` is not used.
- **Why:** Authlib 1.9.10 has no RFC 8707, no CIMD, no FastAPI server integration, and only synchronous hooks over our async SQLite. Its PKCE falls back to `plain` when no method is sent, and its single-use code is two separate hooks. Everything security-critical (atomic codes, rotation, `resource`, CIMD) would have been ours anyway, plus a sync adapter and a second SQLite access style.
- **Alternatives:** Authlib with a thread adapter (rejected, above). A vendor (WorkOS, Stytch, Descope): rejected in Item 139, and the spike gave no reason to reopen it.
- **Evidence:** Authlib source (`rfc6749/authorization_server.py`, `rfc7636/challenge.py`, `rfc9207/parameter.py`; nothing matches "8707" or "metadata document"); `mcp` 2.3.0 source (`server/auth/middleware/bearer_auth.py`, `lowlevel/server.py`).
- **Revisit if:** we add a second grant type, confidential clients or DCR; or a maintained async library appears with CIMD and RFC 8707.

## Item 142: the client allowlist is configuration, and an unlisted client_id is logged (2026-11-29)

- **Status:** approved by Jack as built (2026-11-29).

- **Decision:** `MCP_CLIENT_IDS` (JSON, URL → consent name), defaulting to Claude Code's and ChatGPT's published URLs. Any other client_id is refused (`invalid_client`, shown as a page) and logged in full.
- **Why:** claude.ai's hosted-app client_id URL is not published (Anthropic's authentication doc, fetched 2026-11-29). Phase 0's first attempt from claude.ai will be refused, and the log line names the URL to add. A client_id is a public identifier, so logging it is safe.
- **Also:** loopback redirects on any port are allowed only for Claude Code's client_id (`cimd.LOOPBACK_CLIENTS`), and only where its document lists the same loopback host and path.
- **Revisit if:** Anthropic publishes the URL (then put it in the defaults), or ChatGPT turns out to use `chatgpt.com/oauth/{callback_id}/client.json` (a pattern rule, PRD §7).

## Item 143: ChatGPT's `private_key_jwt` document is accepted as a public client (2026-11-29)

- **Status:** **superseded by Item 148** (built 2026-11-29): ChatGPT's assertion is now verified. Kept for the record.

- **Decision:** a client document declaring `token_endpoint_auth_method: private_key_jwt` is accepted and treated like `none`: PKCE binds the code, no client authentication is checked, and a `client_assertion` on a token request is logged and not verified. Any other declared method is refused.
- **Why:** ChatGPT's stable document (`https://chatgpt.com/oauth/client.json`, fetched 2026-11-29) declares `private_key_jwt`. A strict rule would refuse ChatGPT before Phase 0 learns anything. Verifying the assertion means fetching ChatGPT's keys under the same restricted policy plus JWT checks: real work for a client the PRD promises nothing for.
- **Risk:** no worse than a public client. The client_id is allowlisted, redirects match its document exactly (chatgpt.com only), and PKCE S256 is required.
- **Revisit if:** ChatGPT is ever to be supported (then verify `private_key_jwt` and advertise it), or Phase 0 shows ChatGPT refuses an authorization server that advertises only `none`.

## Item 144: `/mcp` is stateless JSON, never sees cookies, and answers 401 with the PRD's exact header (2026-11-29)

- **Decision:**
  - `stateless_http=True, json_response=True`: no per-session state in the one worker, so a deploy can't strand a client.
  - The SDK's DNS-rebinding Host/Origin check is off. That check guards localhost servers. Ours is public and bearer-only, and the check would refuse any client whose Origin we haven't recorded yet.
  - An ASGI wrapper drops the `Cookie` header (PRD §7: `/mcp` never reads cookies) and rewrites the 401's `WWW-Authenticate` to `Bearer [error="invalid_token", ]resource_metadata="<origin>/.well-known/oauth-protected-resource", scope="parcels.read"`. The SDK's header has no `scope`, and Claude reads the scope from it.
  - Protected-resource metadata is served at both `/.well-known/oauth-protected-resource` (the PRD's header value) and `/.well-known/oauth-protected-resource/mcp` (RFC 9728's path-aware location, which Claude probes first when there's no header).
  - The token verifier refuses an account taken off the allowlist (a 401). A lapsed Pro plan is not a 401: the tool returns `isError` (PRD §4).
- **Revisit if:** a client needs SSE (progress during a 40 s cold build, the MVP's `get_parcel_profile`), or needs sessions.

## Item 145: consent is a backend page; its decision goes through the site's CSRF check (2026-11-29)

- **Decision:** `GET /oauth/authorize` validates the request, parks it in memory for 15 minutes under a random id, and shows one of four server-rendered pages: sign-in (the site's Google/Apple/Microsoft links, `next=/oauth/authorize?request=<id>`), "not available" (off the allowlist), "part of Pro", or consent. Approve and Cancel are posted by `/oauth/consent.js` (same origin, so the site's CSP allows it) with the double-submit `X-CSRF-Token` header. `/oauth/authorize/decision` is not CSRF-exempt.
- **Why:** a plain HTML form can't send the header the site's middleware checks, and the exemptions are limited to `/mcp`, `/oauth/token` and `/oauth/revoke` (PRD §7). Parking the request keeps the sign-in `next` path short (`safe_next` caps it at 500 characters; Claude's `state` and `client_id` URL could pass that).
- **Trade-off:** a deploy during someone's sign-in loses the parked request ("This sign-in link has expired"). The client starts again. One worker serves production, so in-memory is safe.
- **Revisit if:** the MVP's designed SPA consent screen replaces these pages, or production runs more than one worker.

## Item 146: Phase 0's `find_parcel` and the MCP Socrata token (2026-11-29)

- **`find_parcel`:**
  - It reuses the Profile's own resolution (`main._resolve_location`, `_address_candidates`, `resolution.build_resolution`), so it agrees with the site.
  - It returns identity only: PIN, point and candidates. Zoning, lot area, taxes and overlays are listed as `unknown`, "not checked by find_parcel" (zoning comes with `screen_parcels` in the MVP).
  - `identity.pin` is always present, as `null` when withheld.
  - A 10-digit PIN gets `0000`.
  - Out-of-Chicago and unresolvable input returns `status: not_found`, never an error.
- **The MCP Socrata token:** a context variable (`socrata.MCP_APP_TOKEN`) set for the length of a tool call overrides the token on every Socrata request the call makes, City and County. With `MCP_SOCRATA_APP_TOKEN` unset it changes nothing, and startup warns.
- **Known gap:** a result already cached, or shared in flight with a site request (`inflight.shared`), was fetched under whichever token started it. That is acceptable: the point is that abuse through MCP can't get the site's token flagged, and a cached result makes no request.
- **Revisit if:** Socrata usage per token shows the split isn't happening.

## Item 147: two Phase 0 measuring aids, the protocol log line and an opt-in size probe (2026-11-29)

- **Status:** approved by Jack as built (2026-11-29).

- **Decision:**
  - `/mcp` logs one line per distinct (`MCP-Protocol-Version`, `User-Agent`) pair per process (at most 200).
  - Consent logs the redirect URI used.
  - `MCP_SIZE_PROBE=true` adds a `size_probe(chars)` tool that returns that much filler text (capped at 400,000). It is off by default.
- **Why:** PRD §11 asks for each client's protocol version and the largest result it accepted. Phase 0's only real tool returns about 2 KB, so without a probe the second can't be measured. Neither aid touches user data: the filler is fixed text, and the log lines carry no address, PIN or account detail.
- **Revisit:** turn the probe off after Phase 0 (step 6 of `phase0-checklist.md`). Delete it once the MVP's `get_parcel_profile` sizes are known.

## Item 148: verify ChatGPT's signed client assertion (`private_key_jwt`) (2026-11-29, built)

- **Status:** built 2026-11-29 (plan `claude-context/plans/2026-11-29_mcp-connector/private-key-jwt-plan.md`, Steps and Amendments). Dark behind `MCP_ENABLED`; `MCP_REQUIRE_CLIENT_AUTH` off. Supersedes Item 143.
- **Decision:** `/oauth/token` verifies a `client_assertion` (RFC 7523) from a client whose document declares `private_key_jwt` (today only ChatGPT), in `backend/connector/assertion.py`:
  - Keys only from the document's `jwks_uri`, HTTPS on exactly the client_id's host and port, by `cimd.py`'s restricted fetch (public addresses, pinned IP + SNI, no redirects, 5 s, 32 KB). `jku`/`jwk`/`x5u`/`x5c` headers are never read. Keys: RSA ≥ 2048 bits or EC P-256, `use` sig or absent, public parts only.
  - Cached in `oauth_jwks_cache` by Cache-Control (ChatGPT: 5 min). An unknown `kid` refetches once; any refetch or retry is at most once a minute per client. The last good set stays usable for 24 h when a refresh fails; with no usable set the assertion is refused (fail closed, `reason=jwks_unavailable:…`).
  - RS256/ES256 only, the document's `token_endpoint_auth_signing_alg` when declared, the key type matching the algorithm (so `none`, HS*, and a public key used as an HMAC secret are refused before any key is looked at). 8 KB at most.
  - `iss` = `sub` = client_id; `aud` = our issuer or our token endpoint; `exp` required, ≤ 5 min ahead (30 s leeway); `iat`/`nbf` honored; `jti` single use until `exp` in `oauth_assertion_jti` (SQLite, hashed).
  - Schema v25: those two tables + `oauth_tokens.auth_method`. A family that has used an assertion needs one on every refresh (refused as `invalid_client`, nothing rotated or revoked); a family without one may move up, never back.
  - Client authentication is checked before the code is consumed, so a refused request burns nothing.
  - A sent assertion is always verified. A missing one from a `private_key_jwt` client is allowed and logged until `MCP_REQUIRE_CLIENT_AUTH` is on. A `none` client that sends one is refused.
  - `/oauth/revoke` verifies an assertion when sent (bad = `invalid_client`), never requires one.
  - Metadata advertises `private_key_jwt` and `["RS256", "ES256"]` for the token and revocation endpoints; `none` stays first (Claude needs it for CIMD).
  - One log line per token request: `mcp token assertion=verified|absent|refused client=<allowlist name> [reason=…]`, never the assertion.
  - When a request leaves out `client_id` (RFC 7523 §3 allows it), the assertion's unverified `iss` picks the client; verification then requires `iss` = that client_id.
- **Evidence:** ChatGPT's key set fetched 2026-11-29: one RSA 2048 key, `alg: RS256`, `use: sig`, `kid: cimd-20260428030119`, `Cache-Control: public, max-age=300`; recorded as `backend/tests/fixtures/mcp/chatgpt_jwks_2026-11-29.json` and parsed in a test. 59 new tests in `test_mcp_connector.py` (`TestClientAssertion`, `TestClientKeySet`, `TestSchemaV25`) with keys made in the test and no network, including `alg: none`, HS256 with the public key, RS512/PS256, a key in the header, replayed `jti` (also across a restart), wrong `aud`/`iss`/`sub`, the unknown-`kid` refetch limit, fail-closed, the 24 h fallback, and the no-downgrade rule.
- **Choices made while building:**
  - The key set has its own table (`oauth_jwks_cache`) rather than a column beside the document in `oauth_client_cache`: the document may be uncached (`no-store`) while its keys are, and the last-good fallback needs its own `fetched_at`.
  - The token endpoint now reads every client's document (cached), also for `none` clients, to know its method. A failed document read there is `invalid_client`.
  - The refetch limiter is in memory (one worker in production); a restart allows one early refetch, which is harmless.
- **Alternatives:** keep Item 143 (PKCE + exact chatgpt.com redirect, no client proof); Authlib's RFC 7523 client auth (rejected with Item 141); `PyJWKClient` (it fetches with its own urllib client, outside the restricted fetch); an in-memory `jti` set (a deploy inside the 5-minute `exp` would reopen a replay window).
- **Revisit if:** ChatGPT drops `private_key_jwt` or changes algorithm (a refusal with `reason=alg_not_allowed` or `alg_not_declared`); a second client declares it; production runs more than one worker (the refetch limiter); Phase 0 shows ChatGPT keeps sending no assertion even though we advertise it.
