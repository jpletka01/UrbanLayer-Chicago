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

## Item 149: where each MCP limit lives, and when a call is charged (2026-11-29, built)

- **Status:** built 2026-11-29 (`backend/connector/limits.py`), dark behind `MCP_ENABLED`. Values are PRD §8's, unchanged.
- **Decision:**
  - **Memory** for the short windows: 3 calls at once and 30 a minute per user, and 4 cold Profile builds at once for everyone. Production runs one uvicorn worker, and a deploy resetting a minute's count costs nothing.
  - **SQLite** for the long windows: units per Chicago day (300) and month (3,000), and screened addresses per day (200), all summed from `mcp_calls.units` (a screen logs one unit per address, so its rows are the screened count). No new counter table.
  - **Checked before the call runs, by its cost.** A lookup, a code call or a screened address is 1 unit; a Profile is 1 when it is already built (or being built by another call) and 5 when this call starts the build. Running calls reserve their units in memory, so three overlapping calls can't each see room meant for one. The database reads come first and the checks and reservation follow with no await between them.
  - **What a call is charged:** its units when it answers or fails inside a source; 0 when refused (a limit, bad input, the allowlist or a lapsed plan). The per-minute window counts admitted calls only, so a client retrying a refusal doesn't lock itself out longer.
  - **A refusal is a tool error** (`isError`) whose text says which limit and when to retry; `mcp_calls` logs `status: limited` with the limit's name as `error_class`.
  - **The 4 cold builds refuse rather than queue.** A queued build would hold the client's request past its own time limit; "try again in a minute" is honest and cheap.
- **Evidence:** `backend/tests/test_mcp_tools.py` `TestLimits`: the 4th simultaneous call refused (three calls held open on an event, the 4th answered at once, the next after them admitted), the 31st call in a minute, a sliding minute, daily and monthly units, reservations, the 61st distinct Profile, the 201st screened address, the 11-address screen, the global cold-build cap (and the slot given back).
- **Alternatives:** every limit in SQLite (an extra write per call for windows a deploy may reset anyway); every limit in memory (a deploy would hand out a fresh day); `usage_counters` rows for units (a second record of what `mcp_calls` already holds); charging refused calls (punishes a client for our refusal).
- **Revisit if:** production runs more than one worker (the memory windows), or Jack's own use meets a limit in normal work (the values are PRD §8's guesses).

## Item 150: the 60-lots-a-day counter moves to SQLite and is shared by Deep analysis and the connector (2026-11-29, built)

- **Status:** built 2026-11-29. Schema v26 (`lot_daily_keys`, `lot_opens`), `backend/lot_opens.py`. Live for Deep analysis on merge (same 60, now surviving a deploy); the connector half is dark.
- **Decision:**
  - One counter per account per Chicago day for both surfaces (PRD §8: "shared with Deep analysis's existing counter"), so a script can't get 60 lots from each.
  - A lot is its PIN10; a unit of a lot already opened, or the same lot again, costs nothing (Deep analysis's existing rule).
  - **No PIN stored:** each lot is `HMAC(day key, PIN10)`. The key is random, made for each Chicago day and kept in `lot_daily_keys`; the key and the day's rows are deleted 48 h later, so a hash can't be tested against guessed PINs after that (Chicago has about 900,000 PINs, so a hash under a known or derivable key could be reversed by trying them all).
  - One conditional insert (`INSERT … SELECT … WHERE COUNT(*) < 60`) decides the 61st, so two requests racing at 59 can't both pass.
  - `delete_user_account` deletes the account's `lot_opens` rows.
- **Evidence:** `TestLotOpens` (60 then refused, a unit of an opened lot free, another account separate, no PIN in the table, old keys and rows deleted, schema v26, account deletion); `test_deep_analysis.py` unchanged except awaiting the now-async `_count_lot` (48 pass).
- **Alternatives:** keep it in memory (a deploy reset it; and the connector's and the site's counts would differ); a key derived from the app secret and the date (not really rotating: anyone with the secret could test any old row); store PIN10s and delete after 48 h (PRD §9 says no plaintext PINs).
- **Revisit if:** the limit is ever raised for Pro (it is anti-scrape, not a plan cap), or the 48 h keep proves too short for a support question.

## Item 151: `get_parcel_profile` and `screen_parcels` are cut from the Profile's own data (2026-11-29, built)

- **Status:** built 2026-11-29 (`profile.py`, `screen.py`, `facts.py` in `backend/connector/`), dark.
- **Decision:**
  - **Facts come from the Profile's provenance** (`provenance.py`), not a second reading of the payload: `our_calculation` → `calculation`, a code table or code text with a section → `code_rule`, else `record`; `withheld` → `unknown` with the reason and no value (the Profile hides those too, prompt rule 38); `low` keeps the value and says so in the caveat. Each fact id maps to one of the eight sections (`profile.section_of`).
  - **Warnings** are the parcel's own coverage notes (`applies: parcel`; they already carry the passed-not-on-map rezoning and the landmark designation, rules 34 and 39), withheld and low-confidence figures (rule 38), a nominal assessment (rule 40), an unconfirmed parcel (rule 30) and the sources that failed today ("unknown, not none"). The every-parcel notes (alderman's role, map lag) are left out: the disclaimer and `code_current_through` say what they say.
  - **Zoning names what it doesn't check** as unknowns: setbacks, parking beyond TOD relief, ground-floor use rules, the building code (the 3-flat test's list); each section not asked for is one `unknown` naming the section.
  - **Walk Score is never asked:** `_scorecard_payload(walkscore=False)` → `_fetch_scorecard_data` → `_scorecard_task(include_walkscore=False)`; the site's default is unchanged. Walk Score fact ids and URLs are also dropped wherever they could appear.
  - **The cache keeps a slim copy** (the provenance, about half of the 102 KB payload, plus a few derived blocks) for 30 minutes, 5 when a source failed (Deep analysis's rule).
  - **Past 40 s** the call returns `building` with the identity, `retry_after_s: 15` and a `must_say` not to state figures yet; the build continues (`inflight.shared(…, keep=True)`) and fills the cache. It returns no partial facts: the full path has nothing safe to show before it finishes.
  - **`screen_parcels`** runs the first screen's functions per address (`_resolve_location` and the zoning point through the same `inflight` keys as `/api/scorecard/first`, `first_lot_facts`, the Title 17 row) plus `find_parcel`'s candidates, 3 addresses at a time, each failure its own row. It doesn't call the `/first` route's payload function because that drops the resolution method `build_resolution` needs, and adding a field to `/first` would change the site's response.
  - **Unit yield arithmetic** is written with two decimals rounded down (11,951 ÷ 1,000 = 11.95 → 11). The site's own string ("= 12.0 → 11") is PRD §12 item 4, left for its own change.
- **Sizes measured (default results, PRD §6's 16,000-character cap):** 1601 N Milwaukee's default Profile 8,311 characters (structured + text); each single section under the cap; all eight sections at once 16,207 (over; not a default, and logged when it happens). A 10-address screen of 12-lot addresses 15,347 before the candidate cap below.
  - Each screen row lists at most 10 candidate PINs (a condominium tower lists hundreds), and if a screen still runs over the cap every row drops to 3; the row says so and points to `find_parcel`, which lists them all.
- **Alternatives:** a hand-written view per section from the payload's `context` (two readings of one fact could drift); returning the first screen's facts on `building` (zoning and lot area only, from a different path; the model would likely answer from them and skip the retry); a second `screen` route on the site.
- **Revisit if:** Phase 0 records a client that accepts much less than 16k (cut the default sections), or the all-sections size matters in use (shorten the repeated ACS notes).

## Item 152: the code tools tell "unavailable" from "nothing matched" (2026-11-29, built)

- **Status:** built 2026-11-29 (`backend/connector/code.py`; `vector_search.semantic_search` / `get_full_section` gain `raise_on_error=False`), dark.
- **Decision:**
  - `raise_on_error=True` makes a Qdrant failure raise `CodeSearchUnavailable`; the connector answers `status: unavailable` with a `must_say` not to answer from memory. Chat and every other caller keep today's empty answer (the default is unchanged; a test pins it). Any other failure on the way (the embedding model) is also `unavailable`.
  - An empty search is `not_found`, saying that no match is not proof the code is silent.
  - `search_code`: up to 5 excerpts of at most 2,200 characters, a title filter applied after a wider search (4× the limit, at most 20), cross-references listed by id (not expanded: `get_code_section` fetches one), `amended_since` per section.
  - `get_code_section`: 11,000 characters at a time with `start` / `next_start` (the Title 17 bulk tables run to 30,000), and a `must_say` to read the rest before saying what the section doesn't contain. A section not in our text says so and names the ordinance that adds it when one does (the `/section` route's rule).
  - **Links:** American Legal's Chicago code, with the exact section beside it. Its section pages are addressed by node ids (`0-0-0-563405`) we don't hold, so a guessed deep link would be a made-up URL.
- **Evidence:** `TestCode`: Qdrant refused at the HTTP layer (MockTransport) gives `unavailable` for both tools while `semantic_search("x")` still returns `[]`; paging, amendments, a bad section id, five long hits under the cap.
- **Alternatives:** change `semantic_search` to always raise (every chat caller would need a try); expand cross-references inline (five excerpts plus their references overran 16k).
- **Revisit if:** we index American Legal's node ids (then link each section), or the 2,200-character excerpt cuts off rules the model needs.

## Item 153: the envelope's new fields, ChatGPT's sign-in-again hint, and the server instructions (2026-11-29, built)

- **Status:** built 2026-11-29, dark.
- **Decision:**
  - `Envelope` gains optional `retry_after_s`, `sections`, `rows` (`ScreenRow`: index, address, status, identity, facts, warnings, link) and `code` (`CodeText` with `Amendment`s). Optional, so `find_parcel`'s result is unchanged; every tool publishes the same `outputSchema`.
  - **`_meta["mcp/www_authenticate"]`** (a list with our `Bearer error="invalid_token", resource_metadata=…, scope=…` value) on the one tool error where signing in again helps: the account behind a valid token can't use the connector any more (removed from the allowlist or deleted between the token check and the call). A lapsed plan doesn't carry it: signing in again wouldn't help (PRD §4).
  - Server `instructions` give the order (find or screen, then profile, then code) and the honesty rules in one paragraph; each tool description says when to call it and what it doesn't cover. As the PRD says, hosts may not show these, so the rules also ride in each result.
  - Tool inputs are plain lists and strings validated by our code (not SDK-side limits), so a refused input still logs an `mcp_calls` row; `sections` is a `Literal` list so the model sees the eight names.
- **Evidence:** `TestSizesAndLogs` (the `_meta` list on a gone account, none on a lapsed plan; no PIN, address, query or section in any `mcp_calls` or `lot_opens` row after one call of each tool); `test_tools_list` (five tools, read-only, `openWorldHint` false for the code tools only).
- **Revisit if:** Phase 0 shows ChatGPT reads the hint from a different shape, or a client ignores `instructions` in a way the 3-flat test exposes.

## Item 154: the account endpoints are their own router, registered only with the flag on; a connection is a token family (2026-11-29, built)

- **Status:** built 2026-11-29 (MVP, account half). Dark behind `MCP_ENABLED`. No schema change.
- **Decision:** `backend/connector/accounts.py`, mounted by `install()` beside `oauth.router`, so with the flag off the routes don't exist (404) and nothing new is imported:
  - `GET /api/connector` → `{url, signed_in, allowed, pro}` (cookie session optional). `url` = `config.resource_url()`; `allowed` = on `MCP_ALLOWED_USERS`.
  - `GET /api/connector/connections` (`require_auth`) → one row per **token family**: `id` (the family), `client` (the allowlist's name, never the client's own document; a client since dropped from the allowlist shows its host), `connected_at` (the family's first row), `last_used_at` (newest stamp: `store.touch_family` on each allowed tool call, and refresh rotation).
  - Listed only while the family has an active, unexpired refresh token: revoked, reused or idle-expired families are gone, so they aren't shown.
  - `DELETE /api/connector/connections/{family}` (`require_auth`, the site's CSRF check) → one `UPDATE … WHERE family = ? AND user_id = ? AND state != 'revoked'`. Not this account's, unknown, malformed (not 32 hex) or already revoked = 404, never 403, so ids can't be probed. Access and refresh tokens die together: the next `/mcp` call is a 401 with `resource_metadata`, and the refresh is `invalid_grant`, so the client has to ask for consent again.
- **Why a family:** one consent = one family; rotation adds rows to it, so per-token rows would list one connection many times. The family id is a random handle, not a credential (it can only be used with the owner's cookie and CSRF token).
- **Why not in `store.py` / `server.py`:** the sibling MVP session owns `server.py`, the tools and schema v26; these queries are read/revoke only and live with their routes.
- **Evidence:** `backend/tests/test_mcp_accounts.py` (18 tests): list, rotation keeps one row, another account's family listed never and revoked never (404, its token still works), revoked/expired not listed, revoke → `/mcp` 401 and refresh `invalid_grant`, other connections unaffected, twice = 404, CSRF required, and a subprocess boot with the flag off where all three routes are 404 and `mcp` isn't imported.
- **Revisit if:** the sibling's v26 adds a connections table or a client display name per family (then read it here), or a client keeps one family across re-consents.

## Item 155: the site shows the connector only when the backend says it's on, and `/connect` only to the allowlist (2026-11-29, built)

- **Decision:** every connector surface asks `GET /api/connector` (`app/connect/useConnector.ts`) and renders nothing on a 404:
  - `/connect`: the ordinary 404 page unless the answer says `allowed` (signed in and on the allowlist). The private rollout stays private while the flag is on for Jack.
  - Settings → Connected apps: a section only when the answer says `allowed`, or the account still has a connection (taken off the allowlist, it must still be able to revoke). `settingsModel.sectionsFor({hasConnector})`.
  - `/privacy` → "Connected AI apps": whenever the flag is on, for anyone. A policy describes what the service does, not who may use it.
  - No link in the side panel or navigation. Settings' section links to `/connect`; `/connect` links to Settings and Privacy.
- **Flag off = production unchanged:** tests for each surface with the endpoint mocked to answer null (`settings.test.tsx`, `connect.test.tsx`), plus the backend boot test. The one invisible difference: `destinations.ts` names `/connect` `connect` for `page_view` (it was `not_found`).
- **Alternatives:** a build-time `VITE_` flag (rejected: two switches that can disagree, and a rebuild to flip); a field on `/api/auth/me` (rejected: every page would carry a connector field, and `auth.py` isn't the connector's).
- **Revisit when** the connector opens beyond the allowlist: then `/connect` shows to everyone (with sign-in and "part of Pro" states) and Settings shows the section to Pro accounts.
- **Amended after the live sweep (2026-11-29, after #291):** asking `/api/connector` on every `/privacy` visit with the flag off logged a 404 in each visitor's console (`npm run sweep:live`: `404 /api/connector` on `/privacy`, desktop and phone). Now `/api/auth/me`, which every page already asks, carries `connector: true` only while `MCP_ENABLED` is on (key absent otherwise, so the answer is unchanged), and `useConnectorStatus` asks `/api/connector` only then. With the flag off no connector request is made at all. This reverses the alternative rejected above: the auth answer carries one optional key, a smaller cost than a console error on a public page. Tests: `test_mcp_accounts.py::TestAuthMeSwitch`, the "asks nothing" cases in `connect.test.tsx` and `settings.test.tsx`.

## Item 156: `/connect` says what §4 says, one block per client, no section list (2026-11-29, built)

- **Decision:** `app/connect/ConnectNextPage.tsx`: the URL in a read-only field with Copy; Claude's five steps and its plans line ("Free, Pro, Max and Ultra can add custom connectors (Free can add one). On Team and Enterprise, an Owner adds it first."); ChatGPT's four steps with an **Untested** pill and its plans line (Business, Enterprise and Edu on the web; Pro read and fetch only; Plus isn't listed; no mobile; "We haven't tested ChatGPT yet"); "What it shares" = §4's consent wording verbatim (Claude or ChatGPT, Anthropic or OpenAI) plus the screening disclaimer. Each client's help page (PRD §14 sources) opens in a new tab. A free allowlisted account sees "The connector is part of Pro" + See plans.
- **Why no section list:** the page is four short blocks on one screen-and-a-half; the chat-list pattern (Item 130's `AppFrame secondary`) is for pages whose sections are shown one at a time. Settings → Connected apps joins Settings' existing section list.
- **Wording:** client menu names (Customize, Connectors, Add custom connector, Detected, Plugins, Add custom MCP server) stay in English in the Spanish catalog, since that is what those apps show.
- **Revisit if:** Phase 0 shows the clients' menus differ from §4 (the real-client checklist), or ChatGPT is tested on a supported plan (drop the pill, reword the plans line).

## Item 157: the privacy section is translated, unlike the rest of `/privacy` (2026-11-29, built)

- **Decision:** `app/connect/ConnectorPrivacy.tsx`, placed after "What we don't do": what you send us, what we return, whose policy applies, what we log (one row per call: account, app, tool, outcome, time; no addresses, PINs or questions; the distinct-parcel count kept as a scrambled value under a daily key, deleted after 48 h; rows kept 90 days and deleted with the account, with the app's access), and how to disconnect. Strings `connect.privacy.*` in `next`, English and es-MX.
- **Why translated:** the task asked for both languages for every new string; `/privacy` itself stays English only (Item 125).
- **Coupling:** the logging sentence matches what the sibling MVP built (Item 150, `backend/lot_opens.py`: `HMAC(day key, PIN10)` under a key made per Chicago day, key and rows deleted after 48 h; `mcp_calls` kept 90 days, checked on rebase 2026-11-29). If the limiter changes what it stores or how long, this sentence changes with it.
- **Revisit if:** `/privacy` is ever translated as a whole (then this section moves into it), or the limiter's design changes.

## Item 158: Revoke is two clicks in place, and "last used" is a day (2026-11-29, built)

- **Decision:** each Connected apps row = the client name, "Connected <day> · last used <day>" (or "not used yet") in the reader's language, and Revoke → "Disconnect Claude?" with Revoke / Cancel in the row (the Delete all chats pattern). Done = a status line "Claude disconnected."; a failure keeps the row and says so. A 404 on revoke counts as done (already gone).
- **Why not a dialog:** a revoke is undone by connecting again; the typed-word dialog is kept for deleting the account.
- **Why a day, not a time:** the stamp moves on every tool call; minutes add nothing to "is this still in use".
- **Revisit if:** people revoke by mistake (then a dialog), or several connections from one client need telling apart (then show the redirect host or the client's surface).

## Item 159: a refresh that loses to a revoke mid-rotation is refused, its new pair revoked (2026-12-05, built)

- **Found by:** the planning session's review of the OAuth code after the MVP merged (Jack asked for it 2026-12-05).
- **The bug:** `store.rotate_refresh` marks the old refresh token rotated, then inserts the new pair in separate statements on the one shared aiosqlite connection. Another request's statements can run between them, so a family revoke landing there (refresh reuse, Revoke in Settings → Connected apps, account deletion) revoked every row then in the table and missed the new pair, which was then inserted active. The connection survived its own revoke.
- **Decision:** after inserting the new pair, look for any revoked row in the family; if there is one, revoke the family again and refuse the refresh (`RefreshRefused("revoked")`, `invalid_grant`). Statements are serialized, so a revoke either ran before that check (caught) or runs after the inserts (covers them).
- **Rejected:** an explicit transaction (`BEGIN IMMEDIATE`): the connection is shared by the whole app, so a transaction here would also wrap other requests' statements; a per-family asyncio lock: one process today, but it fixes only this path, not a revoke from another code path.
- **Tests:** `test_revoke_between_rotation_and_insert_kills_the_new_pair` (fails without the fix); `test_simultaneous_refreshes` now asserts no active token is left in the family, whichever way the race goes.
- **Revisit if:** the app moves off one shared connection or one worker; then the rotation should be one transaction.

## Item 160: `get_deep_analysis`, the Deep analysis tab's data as a connector tool (2026-12-05, built)

- **Status:** built 2026-12-05 (`backend/connector/deep.py`), dark behind `MCP_ENABLED` and the allowlist like every tool. PRD §5, §8 and §11 "Phase 2".
- **Contract:**
  - **Input:** `pin` (10 or 14 digits; an address is refused with "call find_parcel first", as `get_parcel_profile` does) and `sections`, drawn from `build`, `approval`, `money`, `market`. Default `build, approval`.
  - **Data path:** the Deep analysis tab's own: `report_builder._fetch_report_data(rasters=False, walkscore=False)` → `deep_analysis.build_payload` (the tab's JSON) + `report_provenance.entries_for_report` (the Profile's provenance plus the zoning cache's AI-read entries; rent entries added back from `build_provenance`, since the PDF drops them). English only (the outside model translates). No model call anywhere on the path (the tab's own guarantee, `test_deep_analysis.py`), no Walk Score request (`_fetch_report_data` gains `walkscore=`, passed to `_fetch_scorecard_data`; the site's default is unchanged).
  - **Sections:**
    - `build`: the district, lot and building area and the Title 17 table rules (FAR, height, lot area per unit) from the provenance; the **AI-read** setbacks, parking, use lists and notes (Item 161); our calculations: the floor area FAR allows (FAR × lot area), how much of it the building uses, the unit yield (two decimals, rounded down, as `get_parcel_profile`), the lot's frontage and depth from the County outline, and the footprint left inside the AI-read setbacks (flagged approximate when the tab's own `envelope_geometry` says so); adjoining districts (record). Unknowns: the building code, ground-floor use rules, parking when the cache has none.
    - `approval`: UrbanLayer's approval pathway reading (complexity, typical timeline, modifiers) and the "for" and "against" signals, each a `calculation` whose caveat says it is our rule-of-thumb from the overlays and the AI-read use lists, not a City determination; planned development, landmark, ward and alderman (records); open violations at the address (record); the tab's checklist: what the analysis checked is not repeated, what it couldn't check today is an `unknown`, and title, survey, utilities and soil are `unknown` "the buyer's own step".
    - `money`: the Profile's tax and value entries (assessed value, implied market value, effective rate, tax estimate, through the same `facts.py` rules: withheld = unknown, low = caveat), the last recorded sale (record), the land-value range from vacant-land comps (calculation, with n) and the nearby-sales read (calculation, with n). Unknown: build cost, soft costs, financing and cap rates (see below).
    - `market`: the community area's median sale price by building type with n and year (record), what a new condo sells for per sq ft here and a new 2-6 unit building whole (calculation, with its band and n: the committed `new_construction_price.json`), and rents by bedroom from the Profile's provenance (`area.rent.*`: Census tract or PUMA medians with margins, HUD's ZIP standard; withheld ones are unknowns).
  - **Warnings:** the Profile's (approximate identity, withheld, low confidence, parcel coverage notes, failed sources) plus `ai_read` (Item 161) and `envelope_approximate` when the footprint is a guess.
  - **Timing:** a cold build is the Profile's data path plus five more lookups (adjacent zoning, the address's permits and violations, comps, nearby construction). The same 40 s deadline: past it the call answers `status: building` with `retry_after_s: 15`, and the build (`inflight.shared(keep=True)`, its own key) fills the connector's cache for the retry. Kept 30 minutes, 5 when a source failed (the tab's rule).
- **Units, limits, entitlement:**
  - **Units:** 5 when this call starts the build, 1 when it is cached or already being built (the Profile's values; the five extra lookups are about a sixth more requests, and the Profile's own lookups are mostly warm in the retrieval caches by then).
  - **The 60 lots a day:** a Deep analysis counts the lot in the same `lot_opens` counter as the site's Deep analysis and `get_parcel_profile`. A lot already opened today on any of the three costs nothing; a 61st refuses with the Profile's message.
  - **Cold builds:** it takes one of the same 4 global cold-build slots as a Profile.
  - **Entitlement:** every connector call already requires Pro (`_run_tool`), and on the site Pro has Deep analysis without limit (`entitlements._unlimited`). So no entitlement check runs, nothing is claimed, and the free account's one free analysis is never touched (a free account can't reach a tool at all).
- **Left out on purpose:**
  - **The calculator's assumptions** (build cost $250/sq ft and its range, soft costs, loan terms, cap rates, profit target; `deep_inputs.ASSUMPTIONS`). They are stated industry defaults the page asks the builder to replace, not records about this lot. In a result, a model would likely run a pro forma on them and present it as ours. The tool lists them as one `unknown` ("ask the user for their own numbers") instead.
  - **The envelope's geometry** (the outline, the edges and the inset polygon): coordinates a model can't use, and several KB. The footprint's area and the setbacks come back; the drawing is on the site (`view_on_urbanlayer`).
  - **The saved project** (`deep_projects`): the account's own data, which PRD §3 keeps out ("no saved lots").
- **Why its own build and cache, not the tab's (`deep_analysis._analysis`):** the tab's run asks Walk Score (its `_fetch_report_data` uses the site default), and a connector call must never cause a Walk Score request (PRD §9). The tab's cached payload also carries no provenance, so its figures couldn't be labeled by kind. The cost: a lot opened on the site and then through the connector is built twice within 30 minutes; the per-source retrieval caches make the second build mostly warm.
- **Alternatives:** read the tab's cache when it is warm, building only on a miss (two shapes of the same answer, one without labels); return the tab's whole payload (about 20-40 KB with the outline and envelope: over the 16k cap); one section only (the default would then run over 16k on a lot with long for/against lists).
- **Found while building:** the report's synthesis reads a missing building area as 0 (`bldg_sqft or 0`), so 1601 N Milwaukee (two stories on record, no floor area) came back "Vacant lot with full development capacity" and "0% of the allowed floor area used". The connector now says the share used is unknown and drops the two "vacant" signals when the building area is missing on a lot that isn't vacant-land class (1xx). The site's tab and PDF still show it; PRD §12 item 8.
- **Evidence:** 1601 N Milwaukee built from public sources on 2026-12-05 with no model and no Walk Score key (`backend/tests/fixtures/mcp/deep_kept_1601_milwaukee_2026-12-05.json`), sizes measured as Item 151 did: default (`build, approval`) 11,670 characters; `build` 8,235, `approval` 5,450, `money` 4,142, `market` 6,675, `money, market` 8,687; all four 18,223 (over the cap, opt-in, logged). `TestDeepAnalysis` (14 tests).
- **Revisit if:** the assumptions are wanted as a labeled fifth kind of input (then name them `assumption` with their sources and ranges, and say so in `must_say`); the Deep analysis tab gains a figure the tool should carry; Jack's use shows `money` or `market` asked for every time (then make them default and re-measure).

## Item 161: an AI reading is its own kind of fact, `ai_read`, never a code rule (2026-12-05, built)

- **Decision:** the envelope's `facts[].kind` gains a fifth value, `ai_read`: a value read from the Municipal Code text by a model offline (the zoning cache, `zoning_cache.py`, built by `zoning_cache_build.py` with Haiku from the district's full bulk section) and not verified by a person. It carries `section` (the section the extraction read, from `get_cached_zoning_meta`) and `as_of` (the code text the cache was checked against). Used today for `zoning.setbacks` (front/side/rear in feet), `zoning.parking`, `zoning.permitted_uses`, `zoning.special_uses` and `zoning.notes`, only when the standards came from the cache (`extraction_confidence` high or medium; table-only standards have none of these, and none is claimed, as in `report_provenance`).
  - Any `ai_read` fact brings a warning: "The setbacks, parking and notes marked ai_read were read from the code text by AI and haven't been checked by a person. Say so, and quote §… with get_code_section before relying on them."
  - A calculation built on one says so in its caveat (the buildable footprint: "built on the AI-read setbacks; a screening drawing, not a survey").
  - `schema_version` stays 1: the change is one more enum value, and every result still validates against the published `outputSchema` (the tools publish the same `Envelope` model, so the schema updates with it).
  - The server `instructions` name the fifth kind.
- **Why not `code_rule` with a caveat:** the PRD's line is that code rules are cited table values; a model repeats the kind, not the caveat. **Why not `record`:** it isn't a public record either. **Why not `unknown`:** the value is useful (B3-2's 30 ft rear setback for floors with dwellings) and the site and the PDF already show it, captioned "Read by AI".
- **Also:** `facts.py` gives `zoning.tod_benefits` its unit when the provenance carries it as a bare number ("required parking can be cut by up to 100%"), for `get_parcel_profile` as well.
- **Evidence:** the tab and the PDF already label these "Read by AI" (`report_provenance`, tier `ai_extracted`); 57 of 59 cached zones are high confidence, but the cache's own notes show nuance a single number loses (B3-2's front setback is 0 "except when abutting R-zoned lots").
- **Revisit if:** the zoning cache's setbacks are ever checked by a person against the code (then they become `code_rule`), or a client is seen dropping facts of an unknown kind.

## Item 162: `neighborhood_snapshot`, the area around a point, from the neighborhood domain only (2026-12-05, built)

- **Status:** built 2026-12-05 (`backend/connector/neighborhood.py`), dark. PRD §5, §8, §11 "Phase 2".
- **Contract:**
  - **Input:** exactly one of `address` or `pin` (find_parcel's input rules). Resolution: `main._resolve_location` through the same `inflight` key as the site and `screen_parcels`. An `approximate` point is allowed, because the figures describe the area, not the lot, with a `must_say` that the point is the geocoder's street position.
  - **Data:** `neighborhood_domain(lat, lon, community_area=…, address=None, include_walkscore=False)`: the community area's population and income, the census tract's ACS figures with margins, the nearest CTA rail and Metra stations, the nearest Divvy dock, the nearest traffic count, the ward and alderman, and the rents (tract or PUMA by bedroom, the community area's median, the Assessor's model, HUD's ZIP standard, the trend). `address=None` as well as the switch, so Walk Score can't be asked even if the switch were dropped.
  - **Facts:** through the Profile's own provenance: a `ContextObject` holding only the neighborhood and the community area goes through `build_provenance`, and its `area.*`, `geo.*` and `neighborhood.*` entries become facts by `facts.py` (so the tract's high-CV figures are withheld or captioned exactly as on the Profile; Walk Score ids are dropped). All are `record`s except our interpolations (the community area's bracket median is captioned).
  - **Warnings:** withheld and low-confidence figures (as the Profile), an approximate point, the sources that failed today ("unknown, not none"), and one line that tract figures are 5-year survey estimates with margins.
  - **Not parcel facts:** zoning, lot, taxes and overlays are each one `unknown` pointing to `get_parcel_profile`.
- **Units, limits:** 2 units a call (the domain makes about eight public requests: Census Reporter, the FCC tract lookup, CTA's TOD layer, two Socrata datasets, Divvy; a quarter of a cold Profile's). It does **not** count toward the 60 lots a day, which is for full parcel dossiers: these are area aggregates, and the 300 units a day already cap a walk (150 snapshots). No cold-build slot: the domain is one quick parallel fan-out with 15 s timeouts per request.
- **Left out on purpose:** crime, 311, permits and business counts for the community area (chat's area feeds). Each is its own Socrata query with its own time window and row cap; the neighborhood domain is what the PRD and the task named. They are the first candidates if Jack asks for them.
- **Alternatives:** a community-area input instead of a point (the tract, transit and traffic need a point); counting it among the 60 lots (it opens no parcel's data); 1 unit (it is several requests more than a lookup).
- **Evidence:** 1601 N Milwaukee recorded 2026-12-05 (`neighborhood_1601_milwaukee_2026-12-05.json`, 26 entries, no source failed): 8,443 characters. `TestNeighborhood` (5 tests: the switch and `address=None` reach the domain, the MCP Socrata token, 2 units, no `lot_opens` row, a failed source is `partial`, an approximate point).
- **Revisit if:** Jack asks the connector crime or 311 questions (add a `safety` section from `crime_by_community_area`), or the tract figures prove too long in use.

## Item 163: a building with no floor area on record is "unknown", never a vacant lot, on the site too (2026-12-05, built)

- **Decision:** one rule, `report_builder.bldg_area_unknown(prop)`: a missing building area (`bldg_sqft is None`) on a lot that isn't vacant-land class (Assessor class not starting with `1`, or no class at all) is **unknown**. `is_vacant_lot(prop)` is its partner: no building area and the record can be read that way (an area of 0, or none on vacant-land class). The report's synthesis, the Deep analysis tab's payload, the PDF and the MCP connector all use it:
  - `_compute_far_utilization` returns the allowance with `unknown: true` and `existing_sqft`, `utilization_pct`, `unused_sqft` all `None` (`vacant: false`), instead of 0%.
  - `calculate_development_potential(bldg_sqft=None)` gives a `development_surplus_sqft` of `None`, not the whole envelope; the PDF's "Development surplus" lines need a number, so they drop out.
  - The "Vacant lot with full development capacity" and the vacant Opportunity Zone signals fire only on `is_vacant_lot`; the under-improved signal skips an unknown share.
  - The PDF's "FAR utilization" line says the building's floor area isn't on record, so the share it uses is unknown (`dev.far_unknown_pre/post`, en + es-MX).
  - The connector (`connector/deep.py`) calls the same function, so the site and the connector can't disagree; its filter of the two vacant signals stays as a guard.
- **Resolves:** PRD §12 item 8, found while building Item 160.
- **Alternatives:**
  - Return `None` for the FAR utilization when the area is unknown (the connector's way). The PDF would then drop the line without saying why; with `unknown: true` it says the floor area is missing and still gives the allowance.
  - Read the building as present from `stories` or the footprint and estimate an area. That is a fill; filling gaps needs a measured source (Jack's rule), and the Profile already labels footprint-derived areas as estimates. Out of scope here.
  - Also treat `bldg_sqft == 0` on a non-vacant class as unknown. Left alone: an explicit 0 is a record (e.g. a demolished building's lot before the class changes), and the empty-land work (Item 110) handles stale areas in Discovery.
- **Frontend:** nothing to change. The Deep analysis tab reads `envelope` and `inputs` only (not `far_utilization` or the for/against lists), and the Profile's Build tab already shows "not on record" for a missing building area (`profileModel.allowedVsBuilt`). Checked on localhost: 1601 N Milwaukee's Profile and Deep analysis tab render with no console errors.
- **Revisit if:** the Deep analysis tab starts showing the existing building's share or the for/against signals (then show the `unknown` state there), or a measured building-area fill lands for lots like this one.
- **Numbers** (1601 N Milwaukee, PIN 14313320180000, built from public sources on localhost 2026-12-05, no model, Assessor class 5-17, 2 stories, 11,951 sq ft lot, B3-2 at FAR 2.2):
  - **Before → after:** FAR utilization `0%` of 26,292 sq ft (`vacant: true`) → `unknown: true`, share/existing/unused `null`, 26,292 sq ft allowed; development surplus 26,292 sq ft → `null`; "Vacant lot with full development capacity" (Item 160's finding) → absent from the payload's for/against lists (now: grant funding, development corridor, long-held property / landmark, ARO, thin comps, SSA).
  - **Reproduce:** run the backend locally signed in as the dev user and `GET /api/deep-analysis?pin=14313320180000&language=en`; read `far_utilization`, `development.development_surplus_sqft`, `for`, `against`. Tests: `python -m pytest backend/tests/test_unknown_building_area.py` (5 tests: the rule, the unknown lot through synthesis, payload and the en/es PDF, a vacant-class lot still vacant, a known area unchanged).
  - **Not measured:** how many lots citywide have a building but no floor area on record (so how many reports this changes); production numbers (verified live after the merge).

## Item 164: a sale of several parcels on one deed is never a lot's own price (2026-12-10, built)

- **Found:** the live Phase 2 test (2026-12-10, PIN 14313320180000, 1601 N Milwaukee) returned `deep.last_sale` $18,350,000 (2008-03-01, warranty deed) for one lot whose implied market value is $1,592,480. The County's sales row (Assessor - Parcel Sales `wvhk-k5uv`, read 2026-12-10) says `is_multisale: true`, `num_parcels_sale: 5`: one deed sold this PIN, 160000, 170000 and two more for that price. `deep_inputs._last_sale` took any sale of $10,000 or more, so the **site's Deep analysis tab** also started its land price from $18.35M ("the most you can pay for the land" was compared with it). The Profile's own last-sale tile was already right (it shows only `arms_length` sales, and a multi-parcel sale fails that filter).
- **Decision:**
  - `SaleRecord.parcels_in_sale` (excluded from dumps like `arms_length`), from `num_parcels_sale`, else 2 when only `is_multisale` is set, 1 when it is false, None when the row says neither (`retrieval/property.parcels_in_sale`).
  - `deep_inputs._last_sale` = the newest sale of $10,000+ of **this lot alone**; `inputs.multi_parcel_sale` = the newest sale of several parcels when it is newer than that (or there is none), with `parcels`. The site's tab therefore no longer takes a group price as the lot's (for 1601 N Milwaukee it has no lot sale and says so); `api.ts` types the new field, nothing on the page shows it yet.
  - The connector: `deep.last_sale` is the lot's own sale, or an `unknown` pointing to `deep.multi_parcel_sale` (a `record` with price, date and parcel count, caveat "one price for N parcels sold together, not this lot's own price"), and a `must_say` (`multi_parcel_sale`): "The $18,350,000 sale on 2008-03-01 was one price for 5 parcels sold together, not this lot alone; don't present it as this lot's price or value."
- **Alternatives:** withhold the group sale entirely (it is still a true record of when and for how much the assemblage changed hands, and it explains the long hold); divide the price by the parcel count (the parcels differ in size and building; that would be a made-up figure); keep it as `last_sale` with only a caveat (a model repeats the number and drops the caveat).
- **Evidence:** `TestPhase2DataFixes`: the recorded County row parsed (5 parcels, not arm's length), the site inputs with a group sale and an own sale, the tool's facts and `must_say`, and the recorded 1601 N Milwaukee copy (updated: `last_sale` null, `multi_parcel_sale` 5 parcels).
- **Revisit if:** the Deep analysis tab wants to show the group sale (then word it there, en + es-MX), or the report's "long-held property" signal should also say the hold was an assemblage.

## Item 165: below 3 nearby sales, no median, in the Deep analysis as on the Profile (2026-12-10, built)

- **Found:** the live result gave `deep.nearby_sales` `median_sale_price: 310000` from 2 sales, with the caveat "fewer than 3 sales, so no median is meaningful", while `property.comps.median_price` in the same result was `unknown` ("withheld: small_sample").
- **Decision:** `deep.nearby_sales` follows the Profile's rule (`provenance.COMPS_HIDE_N_BELOW` = 3): fewer than 3 sales, or the provenance entry withheld, and there is no `deep.nearby_sales` fact at all; `property.comps.median_price` stays the one `unknown` with its reason (and the `withheld` `must_say`). From 3 sales up the fact names its basis first ("Class 5xx sales within 0.55 mi, last 3 yr (n=5): same Assessor class family, any size (a commercial condominium unit counts), so market context, not a valuation of this lot"), low confidence below 5 as on the Profile.
- **The class filter, checked:** `nearby_comparable_sales` asks Parcel Universe for `class LIKE '<first digit>%'` (5xx for 1601 N Milwaukee's 5-28), so the comps are the same Assessor class family. But class 5 runs from a 599 commercial condominium unit to a whole building: a run on 2026-12-10 near the lot returned a $455,000 sale of PIN 14313050521009 (class 599, a unit PIN) beside a $1,175,000 class 517 building. The $290k-$330k sales were very likely units, not comparable to a ~$1.6M lot. Not changed here: the comps feed the Profile, the PDF and chat, so excluding unit PINs is its own change (PRD §12 item 9).
- **Alternatives:** return the 1-2 sales themselves with no statistic (the kept copy has only the summary, and a model would average them anyway); keep the median with a stronger caveat (the problem the test found).
- **Evidence:** `test_no_median_below_three_sales` (n = 1 and 2: no fact, no 310000 anywhere in the result), `test_median_from_three_sales_names_its_basis`.

## Item 166: margins on survey figures, the area's sales medians, sentence caveats, and Deep analysis under 16k (2026-12-10, built)

- **Margins (found: `neighborhood_snapshot` asked the model to "give the margin with a figure" and no fact carried one):** `Fact.moe` (new optional field, schema stays 1): a survey estimate's 90% margin in the figure's own unit, taken from the provenance's `precision.moe` when the entry is an estimate (it has a coefficient of variation or a stated margin method). The rent trend's margin is for the dollar change beside a percent, so it is left out. The `survey_estimates` warning appears only when a fact carries `moe`, and says what the field is; the server `instructions` say it once for every tool. `get_parcel_profile`'s area facts and the Deep analysis rents get the same field.
- **`area.sales.trend` (found: `value: 6`, the number of years):** `facts.with_sales_series` puts the series itself in the value, group → `[{year, median, n}]`, leaving out a withheld year or one under 30 sales (the artifact's own floor), or drops the fact when the series isn't at hand. Used by `neighborhood_snapshot` (from `summary.rent.sales_trend`) and `get_parcel_profile` (`profile.slim`, from the payload's context).
- **Caveats (found: "...percentage points.; low confidence (high_cv)"):** `facts.join_caveats` joins parts as sentences, and a low-confidence reason is in words: "...percentage points. Low confidence: the margin of error is large next to the estimate."
- **Deep analysis under 16k (found: all four sections 18,223 characters):** trimmed as Item 151 did, never a `must_say`:
  - HUD's five ZIP rents are one fact (`area.rent.hud_safmr`, value by bedroom): the five carried the same 300-character caveat (−1.5k).
  - The code sections that shared American Legal's link are one source listing the sections; each fact still names its own section.
  - The buyer's own checks (title, survey, utilities, soil) are one `unknown`, `deep.not_checked`; a check that couldn't run today stays its own `deep.check.*`.
  - The repeated "Code text current through …" caveat is dropped from code rules (`code_current_through` carries it); the for/against signals drop their `category`; AI notes are clipped at 200 characters, signal details at 200.
  - A result still over the cap is rebuilt compact (6 notes of 140 characters, 5 signals a side of 120, each saying "N of M shown"); warnings are never trimmed.
- **Sizes after** (1601 N Milwaukee, the recorded copy with Item 164's sale and Item 167's notes): all four sections 15,781 (was 18,223); default `build, approval` 10,428 (11,670); `build` 7,399, `approval` 5,044, `money` 4,338, `market` 5,279, `money, market` 7,487; `neighborhood_snapshot` 8,868 (8,443; the margins added 425).
- **Evidence:** `TestPhase2DataFixes` (`test_neighborhood_facts_carry_their_margins`, `test_sales_trend_is_the_series_or_nothing`, `test_sales_trend_through_the_tool_and_the_profile`, `test_caveats_are_joined_as_sentences`, `test_all_four_sections_under_the_cap`, `test_an_oversized_result_is_rebuilt_compact_never_losing_a_warning`).
- **Revisit if:** a lot's all-four result goes compact often in use (then drop the AI notes to a pointer at `get_code_section`).

## Item 167: the zoning cache's AI notes corrected by hand where they read another district (2026-12-10, built)

- **Found:** B3-2's first AI-read note said "B3-2 refers to B-2 district (dash 2 designation)". A scan of all 59 zones' notes (no model call) found that kind of misreading in 19 zones, in two forms: a district named as another, and a district given another dash row of §17-3-0400 (Haiku read the dash-3 row for several dash-1 and dash-2 districts, the same mis-rowing the table authority already corrects for FAR and height since the 2026-07-06 audit). The numbers the connector and the report use (FAR, height, lot area per unit) were already table-authoritative and right; only the notes text was wrong.
- **Corrected by hand against the Title 17 text** (`ingestion/data/sections/17-3-0400.json`, `17-5-0400.json`), 42 lines in `ingestion/data/zoning_cache.json`, no rebuild:
  - **A district named as another:** B3-2 ("refers to B-2"); B1-3 ("not found in provided text", and "B-3" for dash 3 in four notes); B2-3 ("B-3 zoned lot", twice: the code says B- or C-zoned); B2-1 ("B-2-1"); B1-1.5 ("B-1.5", three); B1-1 ("B-1 districts"); C1-5 and C3-5 ("C-5 district" for dash 5); M2-1 ("in M-1 district", with M1's industrial-park setback); M3-1 (M1's industrial-park setback given as its own).
  - **Another dash row's standards:** C3-1 (described as dash 3: FAR 3.0 with affordable increases, heights 50-65 ft, 400 sq ft a unit, 20% efficiency units; it is dash 1: FAR 1.2, 38 ft, 2,500 sq ft a unit, no SROs, 10%); B3-1 (the same dash-3 lot area, heights, FAR and height increases, 20%); B2-1 and C2-1 (dash 2's 1,000 sq ft a unit and 20% for dash 1); C3-2 (dash 3's heights, lot area and transit-served FAR for dash 2); C1-3, C3-3, B3-3 (heights from the transit-served table as the base, and B3-3's 20 ft wall separation for 30); B3-5 and C2-5 (dash 3's transit-served height increase claimed for dash 5); C2-5 (a rear-setback sentence that said "building separation").
  - The code's own "B-3 and C-3 districts" means dash 3 (§17-3-0408-B.2 spells it "B dash 3 and C dash 3"), so notes on dash-3 districts that use it were reworded to "dash-3", not removed.
- **Not audited row by row:** R, D and M districts' values beyond the district-identity scan (their notes named no other district except the two M ones above).
- **A rebuild** (Haiku, a production-credit event, not done) would overwrite these by hand fixes. `test_zoning_cache_notes_read_the_right_district` fails if any note says a district "refers to" another or is "not found", or a B/C note's lot area per unit, efficiency share or transit-served increase is from another dash row; it flags 8 of the 19 zones on the old cache.
- **Alternatives:** a corrections file applied on read (like the table authority) so a rebuild keeps them (more machinery for 42 lines; the test guards a rebuild instead); dropping the notes from the connector (they carry the conditions the numbers lack, e.g. "except when abutting R-zoned lots").

## Item 172: the published output schema accepts fields added later (2026-12-10, built)

- **Found:** right after #303 deployed, every `neighborhood_snapshot` and `get_deep_analysis` result failed in Claude Code with "data/facts/N must NOT have additional properties". The envelope models were `extra="forbid"`, so the output schema in `tools/list` carried `additionalProperties: false`. A client keeps the tool list it fetched when it connected and checks each result against it, so the one optional field #303 added (`Fact.moe`, Item 166) broke every result for every connected client until it reconnected. Only the owner is connected, but on a wider rollout each additive deploy would have broken every user's connector.
- **Decision:** the models keep `extra="forbid"` (our own code still can't build a result with a misspelled field), and the schema we publish drops `additionalProperties` (`envelope._open_schema`, a `json_schema_extra` on the shared base `_Out`). An older schema then accepts a newer result that only adds fields.
- **Still breaking, by design:** a new value in an enum (`kind`, `status`), a renamed or removed field, or a changed type still fails against an older schema. Those are a `schema_version` bump, said in the release notes, not a quiet deploy.
- **Clients that already hold the closed schema** (fetched before this deploy) keep failing until they reconnect once; nothing on the server can reach them (the endpoint is stateless, so no `tools/list_changed` notice).
- **Alternatives:** dropping `extra="forbid"` entirely (loses the guard on our own code); bumping `schema_version` on every added field (clients don't refetch on it, so it wouldn't have helped).
- **Evidence:** `test_published_schema_takes_fields_added_later` validates a result with an added field at every level against each tool's published schema with `jsonschema`; it fails on the old closed schema.
- **Revisit if:** the MCP spec or a client starts refetching tool lists on a version signal; then a closed schema plus a bump would be the stricter choice.

## Item 177: parked sign-ins are capped for everyone (2026-12-10, built)

- **Found:** `oauth._pending` (an authorization request parked for 15 minutes while the visitor signs in) dropped only expired entries. The per-IP limit (60 a minute) bounds one network at about 900 entries, but many networks starting sign-ins they never finish could grow memory without end.
- **Decision:** `config.PENDING_MAX` = 2,000 parked at once (about 1 KB each). When full, the oldest is dropped (its link then says it expired) and a warning is logged; the newest is never refused.
- **Alternatives:** refuse new sign-ins when full (an attacker then locks everyone out of starting one; dropping the oldest at least lets a person retry); move parking to SQLite (persistent, but one worker runs in production and the 15-minute state doesn't need to survive a restart).
- **Numbers:** none measured; production has one allowlisted account, so normal use is a handful.
- **Revisit if:** the warning shows up in the logs, or the connector opens beyond the allowlist.
