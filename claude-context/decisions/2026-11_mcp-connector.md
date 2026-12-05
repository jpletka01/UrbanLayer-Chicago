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
