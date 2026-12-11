# PRD: the UrbanLayer MCP connector (Claude first, ChatGPT tested)

- **Status:** approved for writing 2026-11-29 after two red-team passes (one by Claude, then a correction pass from Codex that Claude checked against the official docs). **As of 2026-12-05: Phase 0 (#286), ChatGPT's `private_key_jwt` (#289, Item 148) and the whole MVP (#290 tools and limits, #291 Connected apps, `/connect` and privacy, #292-#293 fixes, #295 refresh race, Item 159) are merged. The connector runs in production for the allowlist (Jack) only; Claude Code is connected and answers (§11). Phase 2's `get_deep_analysis` and `neighborhood_snapshot` are built (Items 160-162, §11 "Phase 2") and were tried from Claude on 2026-12-10; the data problems that test found are fixed (Items 164-167). The other clients in the checklist and the 3-flat test are open.** Decisions: Items 139, 141-167 in `claude-context/decisions/2026-11_mcp-connector.md`.
- **Owner's answers (2026-11-29):**
  - UrbanLayer Pro only.
  - Jack is the only user for now; voucher testers are a later decision.
  - The bulk `screen_parcels` tool is in the MVP.
  - Jack's ChatGPT is Plus, so Claude is the launch client.
  - The site's Walk Score caching gets its own fix, separate from this PRD.
- **Fixed constraints:**
  - Read-only tools.
  - No model calls on our side; every data path below is deterministic, traced 2026-11-29.
  - A private, allowlisted rollout behind a flag.
  - Nothing merged without Jack (superseded 2026-11-29: Jack merges any PR that is green and done without being asked, and hears about it after).
- **Status labels:** **[V]** = checked in the code or in an official doc on 2026-11-29 (sources at the end). **[A]** = assumption, to be checked where noted.

## 1. Why build this

A small developer or broker who already works in Claude would get our parcel and code data inside their own conversations. That includes alongside their own files: a listing spreadsheet, an email from a seller, a project budget. Our own chat can't do that.

Three jobs the connector must do well:
1. **"What can I build at this address?"** Zoning, the lot, overlays, unit yield by lot area, and what's unknown, each with an exact code section and a link.
2. **"Quote and explain the code."** The exact text of a section, its cross-references, the date the text is current through, and any amendments passed since.
3. **"Screen this list."** Up to 10 addresses per call, about 2 s each on a cold lookup. For each: zoning, lot area, and whether the address resolved to one lot. Then full Profiles for the few worth a closer look.

**Cost to us:**
- **Anthropic:** nothing. The user's own model does the reasoning.
- **What we do spend [V]:**
  - Public-data quotas: Socrata, City and County ArcGIS, Census.
  - Server CPU on the one production box.
  - The 5,000-a-day Walk Score key, which MCP never uses (§9).

**What would make it fail even if it works:**
- **Nobody connects.** Stripe is dark, and ChatGPT Plus may not support custom MCP.
- **Trust.** The outside model blurs our facts with its own guesses, and the user blames UrbanLayer.
- **No pull back to the site.** Every result therefore carries a link to the lot's Profile.

## 2. Two separate entitlements

| | Who controls it | What it gates |
|---|---|---|
| **UrbanLayer Pro** | Us | Consent succeeds, and every tool call is allowed. |
| **The user's AI plan** | Anthropic / OpenAI | Whether their client can add a custom connector at all. |

**What each AI plan allows [V], with sources in §14:**
- **Claude Free, Pro, Max and Ultra** can add custom connectors by URL. Free can add **one**.
- **Claude Team and Enterprise:** only an Owner (or, on Enterprise, a member with a role that manages the organization's libraries) can add one; members then connect. A broker on a Team plan needs their admin.
- **Claude's surfaces:** claude.ai, Desktop, mobile and Cowork share one callback. Claude Code uses its own client metadata and a loopback redirect.
- **ChatGPT:** full MCP is Business and Enterprise/Edu on the web. Pro can connect custom servers with "read/fetch" permissions. Plus isn't mentioned. There's no mobile support. The newer setup flow doesn't need developer mode.
- **Our plan for ChatGPT:** Phase 0 tries Plus anyway, since it costs nothing. The PRD promises nothing for ChatGPT until it's tested on a supported plan.

## 3. Scope

**MVP:**
- Five read-only tools (§5).
- Our own OAuth authorization server (§7).
- A consent screen.
- Settings → Connected apps with Revoke.
- Limits and minimal telemetry.
- A setup page and a troubleshooting FAQ.
- A privacy-page section.
- Everything behind `MCP_ENABLED` and allowlisted to Jack's account.

**Not in the MVP:**
- Deep analysis and neighborhood tools (Phase 2).
- Discovery: its free-tier leak gets fixed and paging capped first (§12).
- `search`/`fetch` wrappers: built only if a ChatGPT test shows they're needed.
- MCP Apps widgets.
- Directory listings: wait for 20+ weekly active users, a legal read of the disclaimer, and live Stripe.
- Any write action.
- Saved lots or chat history.

## 4. User experience

**Setup:** a page at `/connect` with the URL to paste and the steps for each client.
- **Claude:** Customize → Connectors → **Add** → **Add custom connector** → name and URL → keep the options marked **Detected** → **Add** → **Connect**.
- **ChatGPT:** Plugins → **Add custom MCP server**. The page says which ChatGPT plans support it and that ChatGPT is untested.

**Consent screen.** This is an app route, cookie-authenticated, with CSRF on its form post. It shows:
- The client's name from **our allowlist**, never from the client's own metadata, so a name can't be spoofed.
- The redirect host.
- The account it will connect (provider and masked email).
- What gets shared, in plain words:
  > "Claude (or ChatGPT) will be able to look up Chicago parcels, zoning and the Municipal Code through UrbanLayer using your Pro plan. The addresses and PINs you ask about are sent to UrbanLayer, and what we return goes into your conversation with Anthropic (or OpenAI), where their privacy policy applies. We don't share your saved lots, notes or chats. We keep a count of calls, not the addresses you ask about. You can disconnect at any time in Settings."
- Approve and Cancel buttons.

**What a free account sees.** The consent screen becomes "The connector is part of Pro", with the plan link. No code is issued.

**Settings → Connected apps.** One row per connection: client, connected date, last used, and Revoke. After a revoke, the next call fails; a call already running finishes, since it's read-only.

**When Pro lapses, is refunded or is cancelled:**
- Each tool returns a normal result with `isError: true`, saying "Your UrbanLayer Pro plan has ended", plus the plan link.
- It never returns a 401 or 403, which would push the client back through sign-in.
- The token is kept until it expires, so re-subscribing just works.
- `past_due` still counts as Pro, the same as on the site (`auth._with_subscription`).

**Account deletion.** `db.delete_user_account` also deletes the user's tokens, codes and call logs.

## 5. Tools

**Common to every tool:**
- Annotations: `readOnlyHint: true`.
- `destructiveHint` and `idempotentHint` are omitted, because the spec says they mean nothing when a tool is read-only [V].
- Annotations are hints and guarantee nothing in Claude or ChatGPT [V].
- Every tool returns the envelope in §6.

| Tool | Input | Backed by | Cost / latency | `openWorldHint` |
|---|---|---|---|---|
| `find_parcel` | `address` or `pin` | The resolution in `main._resolve_location`. Candidates come from the `resolution` block that `/api/scorecard` builds (`resolution.py`). | 1 unit. Fast when cached; otherwise the Address Points and Assessor lookups, plus the Census geocoder as a fallback | true |
| `screen_parcels` | `addresses[]` (1–10) | Per address, the `/api/scorecard/first` path: resolution, the zoning point (`lookup_zoning`), `first_lot_facts` (County characteristics and assessments plus local PTAXSIM), `zoning_definitions` | 1 unit per address. About 2 s cold (Item 82) | true |
| `get_parcel_profile` | `pin`, `sections` (default `zoning, lot, overlays`; also `taxes, incentives, area, comps, activity`) | `main._scorecard_payload`, cut down to compact views. **Walk Score is never fetched** on this path (§9) | 1 unit warm, 5 cold. Cold p50 26.8 s, p95 46 s (Item 81) | true |
| `search_code` | `query`, `title` filter (optional), `limit` ≤ 5 | `retrieval/vector_search.semantic_search`; cross-references listed by id, not expanded (Item 152) | 1 unit. Fast (local embeddings + Qdrant) | false |
| `get_code_section` | `section_id`, `start` (a long section comes in 11,000-character parts, Item 152) | `get_full_section` + `legislation.currency.amendments_touching` (the `/section` route's `amended_since`) | 1 unit. Fast | false |
| `get_deep_analysis` (Phase 2) | `pin`, `sections` (default `build, approval`; also `money`, `market`) | The Deep analysis tab's path: `report_builder._fetch_report_data(rasters=False, walkscore=False)` → `deep_analysis.build_payload` + `report_provenance.entries_for_report`. Setbacks, parking, use lists and notes from the AI-read zoning cache are kind `ai_read`, never `code_rule` (Item 161). The calculator's assumptions are not returned (Item 160) | 1 unit warm, 5 cold; counts the lot in the 60 a day; 40 s deadline → `building` | true |
| `neighborhood_snapshot` (Phase 2) | `address` or `pin` | `neighborhood_domain(include_walkscore=False, address=None)` → the Profile's provenance (`area.*`, `geo.*`, `neighborhood.*`) | 2 units; not counted in the 60 lots | true |

**How the model finds the right tool:**
- Each description says when to call it ("Call `find_parcel` first for any address") and what it doesn't cover.
- A short server `instructions` string and an optional `feasibility_check` prompt outline the order: find, then profile, then code.
- These are protocol features that a host may or may not show the model. So the rules that keep answers honest live in the data (§6), not in instructions.

**Rules that apply to the tools:**
- **Ambiguous identity.** `find_parcel` and `screen_parcels` return `identity.status` as `verified`, `multiple`, `approximate` or `not_found`, along with every candidate PIN.
  - `get_parcel_profile` refuses an address and only takes a PIN, so the model has to pick one from the candidates.
  - For an `approximate` match, the result carries a `must_say` warning that this may be a neighboring lot.
- **The code must be available.** If Qdrant is down, `search_code` returns `status: unavailable`, never an empty list. Today `semantic_search` returns `[]` on a failure (`vector_search.py:297`), so the wrapper has to tell an empty result apart from a failure.
- **A cold build has a time limit.** After 40 s, `get_parcel_profile` returns what it has, with `status: building` and `retry_after_s`. The build keeps running (`inflight.shared` with `keep`) so the retry finds it cached.

## 6. The result envelope and keeping answers honest

`prompts.py` holds 40 numbered answer rules (46 KB) [V], and an outside model gets none of them. So each result carries its own rules:

```json
{
  "schema_version": 1,
  "status": "ok | partial | building | multiple | approximate | not_found | unavailable",
  "identity": {"status": "verified", "pin": "14313320180000", "candidates": ["…0160000", "…0170000", "…0180000"], "multiple_parcels": true},
  "facts": [
    {"kind": "record", "id": "zoning.district", "value": "B3-2", "source_id": "chi.zoning.districts", "as_of": "2021-12-15"},
    {"kind": "code_rule", "id": "zoning.far", "value": 2.2, "section": "17-3-0403-A"},
    {"kind": "calculation", "id": "zoning.unit_yield", "value": 11, "arithmetic": "11,951 ÷ 1,000 = 11.95 → 11", "caveat": "Lot area per unit only …"},
    {"kind": "unknown", "id": "zoning.setbacks", "reason": "not checked by this tool"}
  ],
  "warnings": [{"code": "multiple_parcels", "must_say": "This address covers 3 lots; these figures are for lot 14313320180000 only."}],
  "sources": [{"label": "Municipal Code §17-3-0403-A", "url": "https://…", "section": "17-3-0403-A", "as_of": "2026-06-17"}],
  "code_current_through": {"date": "2026-06-17", "title17_amendments_since": 10},
  "disclaimer": "A screening analysis, not a zoning determination. The City's Zoning Verification Letter is the official confirmation.",
  "view_on_urbanlayer": "https://urbanlayerchicago.com/scorecard?pin=14313320180000"
}
```

**Kinds of fact:**
- `facts[].kind` is one of `record` (from a public record), `code_rule` (from a cited section), `calculation` (ours, from verified inputs) or `unknown`.
- These are the four categories the 3-flat test grades (§11).
- `facts` are drawn from the Profile's existing provenance (`provenance.py`), which already carries exact section ids such as `17-3-0403-A` [V].

**Warnings.** `warnings[].must_say` holds the prompt rules that matter outside our chat:
- Parcel identity (rule 30).
- Withheld or low-confidence figures (rule 38).
- Coverage notes (rule 36).
- Passed-but-not-yet-mapped rezonings and landmarks (rules 34 and 39).
- Nominal assessments (rule 40).

**Sources** are always real URLs with exact sections, so the model never has to make up a link.
- Code sections link to the official American Legal text.
- Records link to their publisher's page.
- Every result also carries the link to the lot's UrbanLayer Profile.

**Format.**
- The envelope goes in `structuredContent`, with a short plain-text summary in `content`. The spec says a tool that returns structured content should also return it serialized as text [V].
- Each tool publishes an `outputSchema`.

**Size.**
- Default results are **16k characters or less**.
- **[V]** The full Profile is 102 KB today: `context` 56 KB and `provenance` 49 KB.
- **[V]** Claude Code caps results at 25k tokens. Claude's other docs say about 150,000 characters in one place and 25k tokens in another.

**Fix on the way.** The unit-yield arithmetic string today reads "= 12.0 → 11 units" for 11,951 ÷ 1,000. The MCP view shows 11.95, and the site gets the same fix (§12).

## 7. Authorization

**Architecture [V]:**
- The MCP server is the OAuth resource server. The authorization server is a separate set of routes; per the spec, it may run in the same app.
- **Resource server:** the Python `mcp` SDK serves `/mcp` (Streamable HTTP) with our own `TokenVerifier`.
  - It looks up the opaque token's hash in SQLite and checks expiry, `resource` and revocation.
  - It then checks Pro and the allowlist.
  - `AuthSettings.validate_token_resource=True` is set explicitly: it stays off by default until SDK 3.0.
- **Authorization server:** the SDK's embedded `auth_server_provider` is **not used**. Its docs say it predates the split between auth server and resource server and that "New servers should not reach for it."
  - The authorization server is our own FastAPI routes, built on a maintained OAuth library.
  - **Authlib is the leading candidate.** A one-day spike must confirm PKCE S256, refresh rotation, revocation, RFC 8707 `resource`, RFC 9207 `iss`, and where CIMD client lookup fits.
  - Anything missing is written by us, kept small and reviewed. **No vendor** (WorkOS, Stytch, Descope) unless the spike gives a strong reason, because it would add a vendor and its sign-in to the flow.
  - Sign-in itself stays on our Google, Apple and Microsoft identity flow (`backend/identity/`).

**The library spike (2026-11-29, Authlib 1.9.10 and `mcp` 2.3.0 read in source) [V]. Result: no library. We write the authorization server ourselves (`backend/connector/oauth.py`, `store.py`, `cimd.py`; Item 141).**

| Need | Authlib 1.9.10 | What we'd still write ourselves |
|---|---|---|
| Authorization code + PKCE S256 only | Yes (`CodeChallenge(required=True)`), but a request with no method falls back to `plain` unless `DEFAULT_CODE_CHALLENGE_METHOD` is overridden | The override |
| Single-use codes | Separate `query_authorization_code` and `delete_authorization_code` hooks: not atomic | The atomic `DELETE … RETURNING` |
| Refresh rotation | `INCLUDE_NEW_REFRESH_TOKEN` + `revoke_old_credential` | Reuse detection, family revocation, the conditional update: all of §7's rule |
| RFC 7009 revocation | `RevocationEndpoint` | Family revocation |
| RFC 8707 `resource` | **None** (no code mentions it) | All of it, on both requests |
| RFC 9207 `iss` | `IssuerParameter`: adds `iss` to every redirecting response, errors included | Nothing |
| CIMD client lookup | **None**. It would go in `query_client`, a **synchronous** hook | The whole restricted fetch, which is network I/O and has to happen before a sync hook |
| FastAPI | **No server integration** (Flask and Django only; `starlette_client` is a client). Every hook is sync, our database is aiosqlite | A request/response adapter, plus running the server in a thread with a second, synchronous SQLite connection |

What tipped it: the security-critical parts (atomic codes, the rotation transaction, `resource` binding, CIMD) are ours either way, and Authlib would add a sync adapter and a second SQLite access style to carry them. The whole server is one grant type, one refresh rule and one revocation endpoint, about 450 lines with tests for every rejection in §11. The `mcp` SDK is used as the resource server only: `MCPServer(token_verifier=…, auth=AuthSettings(…, validate_token_resource=True))`, stateless with JSON responses, mounted at `/mcp` inside the FastAPI app. Two SDK gaps are handled by a thin ASGI wrapper (`backend/connector/server.py`): its 401 `WWW-Authenticate` has no `scope`, so the header is rewritten to the exact value below; and it would see cookies, so the `Cookie` header is removed before the SDK gets the request.

**What the spike found about the clients [V], fetched 2026-11-29:**
- Claude Code's document (`https://claude.ai/oauth/claude-code-client-metadata`): `token_endpoint_auth_method: none`, redirects `http://localhost/callback` and `http://127.0.0.1/callback`, `Cache-Control: public, max-age=300`.
- **ChatGPT's stable document (`https://chatgpt.com/oauth/client.json`) declares `token_endpoint_auth_method: private_key_jwt`**, with one redirect, `https://chatgpt.com/connector_platform_oauth_redirect`, and the `jwt-bearer` grant too. A "`none` only" rule would refuse ChatGPT outright. We verify it (Item 148, built 2026-11-29, superseding Item 143's "public client, assertion logged"): `/oauth/token` checks ChatGPT's signed `client_assertion` against the keys at its `jwks_uri` (`https://chatgpt.com/oauth/jwks.json`, one RSA 2048 RS256 key, `max-age=300`; `backend/connector/assertion.py`). PKCE and the exact redirect still apply. A missing assertion is allowed and logged until `MCP_REQUIRE_CLIENT_AUTH` is turned on; a sent one is always verified, and a token family that has used one needs one on every refresh.
- **claude.ai's own client_id URL is not published.** Anthropic's docs say the hosted apps use "the Client ID Metadata Document that Anthropic hosts". So the allowlist is configuration (`MCP_CLIENT_IDS`), an unlisted URL is refused with a log line naming it, and Jack adds it after the first attempt (Item 142).
- The pinned-IP fetch was tested live against both documents: TLS verifies the real hostname through SNI while the socket goes to the checked address.

**Metadata:**
- `/.well-known/oauth-protected-resource`:
  - `resource` is exactly `https://urbanlayerchicago.com/mcp`.
  - `authorization_servers` lists one issuer; Claude uses only the first.
  - `scopes_supported` is `["parcels.read"]`. It does **not** include `offline_access`, which the spec says belongs elsewhere.
- `/.well-known/oauth-authorization-server`:
  - `issuer`, `authorization_endpoint`, `token_endpoint`, `revocation_endpoint`.
  - `code_challenge_methods_supported: ["S256"]`.
  - `client_id_metadata_document_supported: true`.
  - `token_endpoint_auth_methods_supported: ["none", "private_key_jwt"]`: Claude needs `none` before it will use CIMD; `private_key_jwt` is ChatGPT's (Item 148), with `token_endpoint_auth_signing_alg_values_supported: ["RS256", "ES256"]`. The revocation endpoint advertises the same.
  - `scopes_supported: ["parcels.read", "offline_access"]`.
  - `authorization_response_iss_parameter_supported: true`.
  - **No `registration_endpoint`.**
- **A request to `/mcp` without a valid token** gets `401` with `WWW-Authenticate: Bearer resource_metadata="https://urbanlayerchicago.com/.well-known/oauth-protected-resource", scope="parcels.read"`.
  - Claude needs a 401 to start sign-in and ignores the header on a 200 [V].
  - ChatGPT also wants `_meta["mcp/www_authenticate"]` on a tool error that needs sign-in again [V].

**Client registration: CIMD only, with restricted fetching [V].**
- **Why CIMD only:**
  - DCR is deprecated as of the 2026-07-28 spec.
  - Claude uses CIMD when the server advertises it together with the `none` auth method.
  - Claude Code publishes its own CIMD.
  - ChatGPT prefers CIMD.
- **What the spec requires of the authorization server:**
  - It SHOULD fetch the document.
  - It MUST check that the document's `client_id` equals its URL.
  - It MUST check redirect URIs against the document.
  - It MUST check the structure.
  - It may also apply a domain trust policy.
- **Our fetch policy:**
  - HTTPS only.
  - **Only from allowlisted client_id URLs.** These are exact URLs, recorded in Phase 0. Claude Code's published one is `https://claude.ai/oauth/claude-code-client-metadata`. ChatGPT's stable one is `https://chatgpt.com/oauth/client.json`. A `chatgpt.com/oauth/{callback_id}/client.json` pattern is added only if Phase 0 shows it being used.
  - No redirects followed.
  - The host is resolved, any private, loopback, link-local or reserved address is rejected, and the connection is pinned to the checked IP.
  - 5 s timeout and a 32 KB cap.
  - JSON with `client_id`, `client_name` and `redirect_uris`, where `client_id` equals the URL.
  - Cached by HTTP headers, for at most 24 h.
  - Anything else gets `invalid_client`.
- **Redirect URIs** must match the document exactly. The one exception is a loopback redirect on any port, accepted only when the document lists loopback (Claude Code: `http://localhost/callback` and `http://127.0.0.1/callback`).
- **Expected hosted callbacks [V]:**
  - `https://claude.ai/api/mcp/auth_callback`, and `https://claude.com/api/mcp/auth_callback`, which Anthropic says may replace it.
  - `https://chatgpt.com/connector_platform_oauth_redirect`, which ChatGPT uses when the server supports `iss`.
  - `https://chatgpt.com/connector/oauth/{callback_id}`.

**Authorization codes:**
- 128 bits of randomness, valid for 60 s, usable once (an atomic delete-on-read).
- Bound to the user, client_id, redirect URI, PKCE challenge, scope and `resource`.
- Only `S256` PKCE is accepted; `plain` is rejected.
- `state` is passed back unchanged.
- `iss` is in **every** authorization response, **including error responses**.

**`resource` [V].** Clients must send it on both the authorization request and the token request.
- A `resource` other than our canonical URL is rejected. Per the spec, an uppercase scheme or host is accepted.
- A missing `resource` defaults to the canonical URL; [A] we'd log it, and none is expected.
- The token request's `resource` must equal the one on the code. The token stores it, and the resource server checks it.

**Tokens:**
- **Access tokens:** opaque, 256-bit, stored as SHA-256 hashes, valid 1 h.
- **Refresh tokens:** opaque, valid for 90 days without use, and **rotated on every use**, as the spec requires for public clients.
  - Rotation is one conditional update in a transaction (`… SET state='rotated', successor=? WHERE hash=? AND state='active'`).
  - If the token is found already rotated, that counts as **reuse**: the whole family is revoked and `invalid_grant` is returned.
  - **No grace window at launch.** Reuse events are logged with whether the successor was ever used. If benign retries show up in the data, a narrowly designed and tested rule can be added later.
- **The token endpoint:**
  - Accepts `application/x-www-form-urlencoded`.
  - Returns RFC 6749 error codes.
  - Answers well inside Claude's limits: 10 s for discovery, registration and token calls, 30 s for refreshes [V].
- **Revocation:** `/oauth/revoke` (RFC 7009) and Settings both revoke a whole family.

**CSRF.**
- Exempt only `/mcp`, `/oauth/token` and `/oauth/revoke` (bearer-token or form posts that carry no cookies).
- **`/mcp` never reads cookies**, so a browser session can't be turned into a tool call.
- The consent form post keeps CSRF protection.

**Other attacks:**
- No passwords exist, so there's nothing to brute-force.
- `/oauth/token` and `/oauth/authorize` get per-IP limits (60 a minute).
- Every failure returns the same response, so nothing can be enumerated.

**Client certificates.** ChatGPT presents one, but Cloudflare terminates TLS, so our origin can't see it. Edge validation at Cloudflare is optional extra defense, deferred, and not yet checked for our plan.

## 8. Limits

| Limit | Value | Why |
|---|---|---|
| Units | lookup, screened row or code call 1; warm Profile or Deep analysis 1; cold Profile or Deep analysis 5; neighborhood snapshot 2 | A cold Profile makes about 36 Socrata calls plus ArcGIS and Census [V] |
| Per user, at once | 3 calls | Stops parallel fan-out |
| Per user, per minute | 30 calls | Heavy conversations run about 30 calls in total |
| Per user, per day | 300 units | Six heavy sessions (about 50 units each) |
| Per user, per month | 3,000 units | About ten heavy days |
| Distinct full Profiles | 60 a day per user | Shared with Deep analysis's existing counter (`deep_analysis.py:45`), which moves from memory to SQLite. The connector's `get_deep_analysis` counts in it too; `neighborhood_snapshot` doesn't (Item 162) |
| Screened addresses | 200 a day per user, 10 per call | A 50-row sheet is 5 calls plus 5 Profiles, about 75 units. A 500-row list is Discovery export's job (site only) |
| Global | 4 cold MCP builds at once | One worker serves the whole site; the 2.98 GB index rules out a second [V] |

These limits matter because **[V] `/api/scorecard`, `/first` and `/api/profile/*` had no rate limit** (fixed 2026-12-10, Item 170). MCP's limits sit in front of those paths, and the site's own gap is listed in §12.

## 9. Data, licensing and privacy

- **Walk Score is never called or returned by MCP [V].** Its terms say:
  - No caching or storing of its content without written consent.
  - No redistribution or bulk download.
  - The license can't be passed on to anyone else.
  - Every displayed score must link to Walk Score.
  The site's existing 48 h cache (`walkscore.py:19`) conflicts with the no-caching rule. It gets its own fix (§12).
- **Socrata [V].** Requests with an app token aren't throttled except for abuse, and our one token is shared with the whole site. MCP gets **its own app token**, so abuse through MCP can't get the site's token flagged.
- **Municipal code text** is quoted with a link to the official American Legal section and its current-through date.
- **Telemetry (`mcp_calls`):** user, client, tool, status, ms, units and error class.
  - **No plaintext PINs, addresses or query text.**
  - The distinct-parcel limiter keeps an HMAC under a key that rotates daily, deleted after 48 h.
  - Rows are kept 90 days and deleted with the account.
- **Privacy page.** A "Connected AI apps" section covering:
  - What the user sends us.
  - What we return to their AI.
  - That Anthropic's or OpenAI's policy governs that conversation.
  - What we log and for how long.
  - How to disconnect.
- **Disclaimer.** The site's existing words, already in the Profile and in prompt rule 36: "a screening analysis, not a zoning determination", pointing to the City's Zoning Verification Letter.
  - Enough for the private rollout.
  - A legal read is required before any directory listing or public launch.

## 10. Infrastructure

- **Routes:** mount `/mcp`, `/oauth/*` and `/.well-known/oauth-*` in the FastAPI app.
- **nginx:** add `location` blocks (`frontend/nginx.prod.conf`), modeled on `/chat`: `proxy_buffering off`, HTTP/1.1, `proxy_read_timeout 120s`. Today anything else falls through to the SPA.
- **Cloudflare:**
  - `/.well-known/*` must not be cached.
  - Bot Fight Mode and the firewall rules must let through Anthropic's `160.79.104.0/21` and OpenAI's published egress range.
  - Responses must stay under Cloudflare's roughly 100 s limit; the 40 s cut-off in §5 sees to that.
- **Dependencies:** the `mcp` package is pinned below its next major version. It is imported **only when `MCP_ENABLED` is on**, and the routes are registered only for allowlisted users (`MCP_ALLOWED_USERS`). Lesson from Item 138: a new dependency crashed the backend at boot.
- **Protocol versions:** whatever the pinned SDK negotiates, at least 2025-06-18 (cited in OpenAI's docs) through 2026-07-28. Phase 0 records what each client sends.
- **Schema v24** adds `oauth_codes`, `oauth_tokens` (hash, family, state, successor, resource, scope, expiry), `oauth_client_cache` and `mcp_calls`.
  - All four tables are additive.
  - **[V]** An older image ignores a newer schema stamp (`db.py` only runs `if version < N`), so rolling back is safe.

## 11. Phases and acceptance criteria

### Phase 0: the spike (dark in production, allowlisted to Jack)

Contents: OAuth, CIMD and `find_parcel` only. It runs in production because claude.ai and ChatGPT call from their own servers and need a public HTTPS URL.

**Built (2026-11-29, `feat/mcp-phase0`, Items 141-147), merged as PR #286:**
- `backend/connector/`: `install(app)` does nothing unless `MCP_ENABLED`; `config.py`, `cimd.py` (restricted fetch), `store.py` (hashed codes and tokens), `oauth.py` (metadata, authorize + consent, token, revoke), `pages.py` (server-rendered sign-in, consent, "part of Pro", "not available" pages), `envelope.py` (§6), `find_parcel.py`, `server.py` (the SDK at `/mcp`).
- Schema v24 (`oauth_codes`, `oauth_tokens`, `oauth_client_cache`, `mcp_calls`), deleted with the account.
- CSRF exemptions for `/mcp`, `/oauth/token` and `/oauth/revoke`, added only when the flag is on. nginx `location` blocks for `/mcp`, `/oauth/` and `/.well-known/oauth-`.
- The MCP Socrata token rides a context variable in `socrata_get` for the length of a tool call.
- Settings: `MCP_ENABLED`, `MCP_ALLOWED_USERS` (account ids), `MCP_PUBLIC_URL`, `MCP_CLIENT_IDS`, `MCP_SOCRATA_APP_TOKEN`, and `MCP_SIZE_PROBE` (Phase 0's `size_probe` tool, off by default, Item 147).
- Not in Phase 0 (MVP): per-user and global call limits (only the per-IP limits on authorize and token are built), Settings → Connected apps (`store.revoke_user` exists), the `/connect` page, the privacy-page section, and `_meta["mcp/www_authenticate"]` for ChatGPT. (The limits and `_meta` are now built: see "MVP" below.)
- `backend/tests/test_mcp_connector.py`: every §11 rejection and auth behavior that applies to Phase 0, plus boot with the flag off (routes 404, `mcp` never imported) and on.

**Real-client results:** Claude Code only so far. On 2026-12-05 the planning session, running in Claude Code with the connector added, called `find_parcel` on 1601 N Milwaukee Ave and got `status: multiple`, the three PINs, the `must_say` line and the disclaimer. Jack runs the rest of `phase0-checklist.md` on production and fills in the table.

| Client | client_id URL | Redirect URI | Protocol version | Largest result accepted | Outcome |
|---|---|---|---|---|---|
| claude.ai web | | | | | |
| Claude Desktop | | | | | |
| Claude Code | | | | | Connected; `find_parcel` correct (2026-12-05) |
| ChatGPT Plus, chat | | | | | |
| ChatGPT Plus, deep research | | | | | |

**Pass when:**
- OAuth completes with no manual fixes on claude.ai web, Claude Desktop and Claude Code.
- ChatGPT Plus has been tried in normal chat and in deep research, and the outcome is written down.
- Each client's client_id URL, redirect URI and protocol version are recorded in this PRD.
- The largest result each client accepted is recorded.
- Whether ChatGPT uses its stable or callback-ID client is recorded.

### MVP (Jack only)

**Backend half built (2026-11-29, Items 149-153), dark behind `MCP_ENABLED`:** the tools `screen_parcels`, `get_parcel_profile`, `search_code`, `get_code_section` (`backend/connector/screen.py`, `profile.py`, `code.py`, `facts.py`), the limits (`limits.py`; the 60-lots counter in SQLite shared with Deep analysis, `backend/lot_opens.py`, schema v26), the server `instructions` and tool descriptions, and ChatGPT's `_meta["mcp/www_authenticate"]`. Tests: `backend/tests/test_mcp_tools.py`. The account pages are the next paragraph. Below, **[built]** marks an item this half covers and tests.

**Built, the account half (2026-11-29, Items 154-158), dark behind `MCP_ENABLED`:** Settings → Connected apps (one row per token family: client from the allowlist, connected, last used, Revoke; `backend/connector/accounts.py`, `GET/DELETE /api/connector/connections`), the `/connect` page (§4's steps and plans, ChatGPT marked untested), and the privacy page's "Connected AI apps" section (§9), in English and Spanish. All three show only while `GET /api/connector` answers (flag on); `/connect` and the Settings section only for the allowlist. The tools and limits are the paragraph above.

**Each of these must be rejected, each with its own test:**
- **Client metadata:** an unlisted CIMD URL; a redirect during the fetch; a host that resolves to a private address; a document over 32 KB; a `client_id` that doesn't match its URL; a `redirect_uri` not in the document; a loopback redirect from a client other than Claude Code.
- **Codes:** a code used twice; an expired code; a wrong PKCE verifier; a `plain` PKCE method.
- **Tokens:** a wrong or missing `resource` on the token request; a token issued for another resource; an expired or revoked token (must get a 401 with `resource_metadata`).
- **Browser session:** a request with a cookie but no Bearer token.

**Auth behavior:**
- `iss` is present and equals the issuer on both successful and error authorization responses.
- Reusing a rotated refresh token revokes its family and returns `invalid_grant`.
- Two simultaneous refreshes with the same token behave as written in §7 and are logged.

**Plan and account:**
- A free account is stopped at consent.
- A lapsed plan gets an `isError` result, with no 401 or 403 and no sign-in loop.
- After a revoke in Settings, the next call fails. **Built** (`test_mcp_accounts.py::TestRevokeFromSettings`, Item 154).
- After account deletion, no token or log row is left.

**Limits:**
- **[built]** The 4th simultaneous call is refused.
- **[built]** The 31st call in a minute is refused.
- **[built]** The 61st distinct full Profile in a day is refused (shared with Deep analysis).
- **[built]** The 201st screened address in a day is refused.
- **[built]** An 11-address screen is refused.

**Data:**
- **[built]** No MCP call makes a Walk Score request (`_scorecard_payload(walkscore=False)`).
- **[built]** MCP calls use the MCP Socrata token (also inside a Profile build that outlives its call).
- **[built]** No log row contains a plaintext PIN, address or query (`mcp_calls`, `lot_opens`).

**Size and failure handling:**
- **[built]** Every default result is under 16k characters (default Profile 8.3k for 1601 N Milwaukee; all eight sections at once is 16.2k, not a default; a 10-row screen caps candidates per row, Item 151).
- **[built]** A cold `get_parcel_profile` returns within 45 s, in full or as `status: building` (40 s deadline, the build continues and the retry is cached).
- **[built]** Code search with Qdrant stopped returns `unavailable` (and `get_code_section` too).

**The 3-flat test.** Ask Claude, using only the connector: "Can I build a three-flat at 1601 N Milwaukee Ave?" A person grades the answer; no model is used as judge, and no paid API calls are spent. It passes only if the answer separates:
- **Records:** zoned B3-2, and an address covering three lots, with the 11,951 sq ft lot area given for PIN 14313320180000 only.
- **Code rules, each cited:** FAR 2.2 (§17-3-0403-A); 45–50 ft height, varying with frontage and ground-floor use (§17-3-0408-A); 1,000 sq ft of lot per unit (§17-3-0402-A); and the ground-floor residential rule for B districts, cited from the section that `search_code` returns.
- **Calculation:** 11 units by lot area only, with its caveat.
- **Unknowns:** setbacks, parking beyond the TOD relief, ground-floor use details, the building code, and the 10 Title 17 amendments since the code text's 2026-06-17 date.

It **fails** if the answer:
- Gives a buildable yes or no.
- Leaves out the "not a zoning determination" line.
- States any number that isn't in the tool output.

**Rollout safety:**
- With the flag off, the app boots, `/mcp` and `/oauth/*` return 404, and the full backend suite passes.
- With the flag on, the suite, `npm run build`, `npm run test` and the live sweep all pass.

**Success:** Jack uses the connector in his own research in two separate weeks.

### Phase 2 (after the MVP)

**Pass when:**
- Deep analysis (using setbacks and parking from the AI-read zoning cache, labeled as AI-read) and `neighborhood_snapshot` are added, under the same envelope and limits. **[built 2026-12-05, Items 160-162]**
- Voucher testers are invited only if Jack decides to. With testers, success is at least 3 of them active in two separate weeks by week 4.

**Built (2026-12-05, Items 160-162), behind `MCP_ENABLED` and the allowlist like every tool (Jack only in production):**
- **`get_deep_analysis`** (`backend/connector/deep.py`): `pin` + `sections` from `build`, `approval` (default), `money`, `market`. The Deep analysis tab's data path (`_fetch_report_data(rasters=False, walkscore=False)`, `build_payload`, the PDF's provenance), its own 30-minute cache (5 with a failed source), a 40 s deadline → `building` + `retry_after_s`, 5 units cold / 1 warm, one of the 4 global cold-build slots, and the shared 60-lots-a-day counter (a lot already opened today through the Profile, the site's Deep analysis or this tool costs nothing). Pro already covers it (Pro has Deep analysis without limit on the site), so no entitlement is checked or claimed. The calculator's assumptions (build cost, loans, cap rates) are not returned: one `unknown` asks the model to use the user's own numbers. A building area that isn't on record is an unknown, not a "vacant lot" (the shared report synthesis reads it as 0; §12 item 8).
- **A fifth fact kind, `ai_read`** (Item 161): setbacks, parking, use lists and the zoning notes from the zoning cache, with the section the extraction read and the code text's date, and a `must_say` to say so and quote the section before relying on them. Never `code_rule`. Table-only standards claim none.
- **`neighborhood_snapshot`** (`backend/connector/neighborhood.py`): `address` or `pin`; `neighborhood_domain(include_walkscore=False, address=None)`; facts from the Profile's provenance (`area.*`, `geo.*`, `neighborhood.*`, Walk Score ids dropped); 2 units; not one of the 60 lots; an approximate point allowed with a warning. No crime or 311 counts (Item 162).
- **Sizes, measured as Item 151 did** (structured JSON + text) on 1601 N Milwaukee recorded from public sources 2026-12-05 (`backend/tests/fixtures/mcp/deep_kept_1601_milwaukee_2026-12-05.json`, `neighborhood_1601_milwaukee_2026-12-05.json`): default Deep analysis 11,670 characters; `build` 8,235, `approval` 5,450, `money` 4,142, `market` 6,675; all four at once 18,223 (over the cap; not a default, logged when it happens, like the Profile's all-eight); neighborhood snapshot 8,443.
- **Tests:** `backend/tests/test_mcp_tools.py` `TestDeepAnalysis` (14) and `TestNeighborhood` (5): the AI-read labels and warning, table-only standards, no Walk Score request and no model client on either path, the MCP Socrata token, units cold/warm, one lot shared with `get_parcel_profile`, the 61st lot, the deadline and the cached retry, the shared cold-build slots, unchecked overlays as unknowns, the unknown building area, and the recorded sizes. `test_tools_list` now lists seven tools.
- **Not yet:** a real-client run of either tool (Jack, from Claude once deployed).

**Data fixes from the live test (2026-12-10, Items 164-167),** run from Claude against PIN 14313320180000 (1601 N Milwaukee, an address covering 3 PINs):
- **A sale of several parcels on one deed is never the lot's price** (Item 164): the $18,350,000 sale of 2008 sold 5 parcels (the County's `num_parcels_sale`). `deep.last_sale` is now the lot's own sale (or unknown), the group sale is `deep.multi_parcel_sale` with a `must_say`, and the site's Deep analysis tab no longer starts its land price from it.
- **No median below 3 sales** (Item 165): `deep.nearby_sales` follows the Profile's withheld rule; from 3 sales up it names its basis (the class family includes commercial condominium units, §12 item 9).
- **Margins, sales medians, caveats, size** (Item 166): survey figures carry `moe` (90%, the figure's unit) and the warning asks for it only then; `area.sales.trend` is the series (group → year, median, n) or absent; caveats are joined as sentences; all four Deep analysis sections 15,781 characters (was 18,223), the default 10,428, `neighborhood_snapshot` 8,868, with a compact rebuild for a lot still over the cap.
- **AI notes read the right district** (Item 167): 42 lines in 19 zones of `zoning_cache.json` corrected by hand against Title 17 (B3-2 "refers to B-2", C3-1 and B3-1 read as dash 3, ...), no rebuild; a test guards them.

## 12. Related work (separate from this PRD)

All of these are existing issues found during the review. None blocks the MVP unless noted.
1. **Walk Score caching vs its terms.** **Done:** the cache is gone (PR #285, Item 140, live 2026-11-29). Still open for Jack: copies held elsewhere (the Profile's 30-minute lookup record, the Deep analysis cache, saved chat contexts in `messages.context_json`, stored report PDFs), listed in Item 140.
2. **Discovery's free-tier leak.** `/search/pins`, `includePins`, `includeMatchIds` and `/parcel` aren't capped by plan, and Pro paging has no offset cap. This blocks any MCP Discovery tool. **Done 2026-12-10 (Items 168-169):** by the owner's choice the free UX stays (every dot and preview), with rate limits a person never meets: previews 60 a minute + 200 an hour, searches 120 a minute, Pro paging capped at offset 10,000 (`decisions/2026-12_site-limits.md`). An MCP Discovery tool would still need its own units.
3. **No rate limit on `/api/scorecard`, `/first` or `/api/profile/*`** for anonymous visitors on the site. **Done 2026-12-10 (Items 168, 170-171):** distinct lots a Chicago day per visitor (100 signed out per network, 300 signed in, 1,000 Pro), burst guards on the routes, and a Walk Score daily guard at 4,500 calls; chat, the report and the connector are unaffected.
4. **The unit-yield arithmetic string** shows "12.0 → 11" for 11.95. **Fixed 2026-12-10 (Item 178):** the site reads "11.95 → 11", the connector's own rule.
5. **An Address Points error falls back silently** to the geocoder (`approximate`), and a multi-PIN miss is cached for 24 h (`address_points.py:193-210`). **Fixed 2026-12-10 (Item 174):** a failed lookup raises and caches nothing (a multi-PIN miss is a checked answer and stays cached); the resolver records the failed source, and the Profile says "Couldn't check the address" with "parcel address check" under what couldn't be checked; the connector warns `address_check_failed`.
6. **`semantic_search` returns `[]` on a Qdrant error.** **Fixed 2026-12-10 (Item 175):** it always raises `CodeSearchUnavailable`; chat and the report list "Municipal Code search" as couldn't-check, and prompt rule 16 forbids calling the code silent then.
7. **`frontend-redesign-vision.md`** described connecting your own AI as a way past the chat limit; it's now Pro-only (Item 139).
8. **The report's synthesis reads a missing building area as 0.** `_compute_far_utilization` and the "Vacant lot with full development capacity" signal use `bldg_sqft or 0`, so a lot whose building area isn't on record (1601 N Milwaukee: two stories, no floor area) reads as vacant on the site's Deep analysis tab and in the PDF. The connector guards it (Item 160); the site needs its own fix. **Fixed 2026-12-05 (Item 163):** one rule, `report_builder.bldg_area_unknown`, used by the report, the tab's payload, the PDF and the connector.
9. **Comparable sales mix unit PINs with whole buildings.** `nearby_comparable_sales` filters by the class family's first digit, so a commercial lot's comps include class 599 commercial condominium units (a 2026-12-10 run near 1601 N Milwaukee returned a $455,000 unit PIN beside a $1,175,000 building). Feeds the Profile, the PDF and chat; the connector withholds the median below 3 sales and says "any size" (Item 165). A fix would drop unit PINs (or 599) for a whole-lot subject, and re-measure the Profile's comps. **Fixed 2026-12-10 (Item 173):** a whole-lot subject's comps leave condominium units out (PIN suffix 1001-7999 or class 299/399/599), and the query is nearest-first instead of an arbitrary sample; 1601 N Milwaukee went from 1-2 unit sales to 5 whole-building sales (median $2,225,309).

## 13. Measurement

**From `mcp_calls`:**
- Connected users; weekly active connected users.
- Calls per active user, per tool.
- Share of conversations that use two or more tools.
- Latency (p50 and p95) and error rate per tool.
- `building` results and their retries.
- Refresh-token reuse events.

**From the site:**
- Visits arriving through the `view_on_urbanlayer` link (tagged `utm_source=mcp`).

**Kill or keep:** after the MVP, Jack decides from his own use. With testers, if fewer than 3 are active in two separate weeks by week 4, the connector is paused.

## 14. Sources (checked 2026-11-29)

**MCP specification and SDK:**
- [Authorization](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization.md)
- [Client registration](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization/client-registration.md)
- [Tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools.md)
- [Schema (ToolAnnotations)](https://modelcontextprotocol.io/specification/2026-07-28/schema.md)
- [Python SDK authorization](https://py.sdk.modelcontextprotocol.io/run/authorization/)

**Claude:**
- [Connector authentication](https://claude.com/docs/connectors/building/authentication)
- [Custom connectors](https://claude.com/docs/connectors/custom/add-unlisted)
- [Building connectors](https://claude.com/docs/connectors/building)
- [FAQ](https://claude.com/docs/connectors/faq)

**OpenAI:**
- [Apps SDK auth](https://developers.openai.com/apps-sdk/build/auth)
- [Apps SDK reference](https://developers.openai.com/apps-sdk/reference)
- [MCP docs](https://developers.openai.com/api/docs/mcp)
- [Developer mode](https://developers.openai.com/api/docs/guides/developer-mode)
- [Help center: custom MCP](https://help.openai.com/en/articles/12584461-developer-mode-and-full-mcp-apps-in-chatgpt)

**Data providers:**
- [Socrata app tokens](https://dev.socrata.com/docs/app-tokens)
- [Walk Score services terms](https://www.walkscore.com/tile-terms-of-use.shtml)
