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
