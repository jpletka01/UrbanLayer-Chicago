# Site anti-scrape limits (2026-12)

The MCP PRD's §12 review (`plans/2026-11-29_mcp-connector/prd.md`, items 2 and 3) found two public gaps. Discovery's
free tier could be scripted around: any dot's preview by `GET /api/discovery/parcel`, up to 120k lot ids through
`includeMatchIds`, no rate limit, and no Pro offset cap. The Profile routes (`/api/scorecard`, `/first`,
`/api/profile/overview`, `/api/profile/part/*`) had no limit at all, while each new lot calls 25+ outside sources,
including Walk Score on every Overview view (not cached since Item 140; the key allows 5,000 calls a day).

Owner's answers (Jack, 2026-12-10): keep the free UX (Item 57: free sees every dot and every preview) and add rate
limits a person never meets but a script does; count distinct lots per visitor per day for the Profile; add a Walk
Score daily guard; at a limit, a plain note plus a sign-in nudge for signed-out visitors, never an upgrade pitch
("free tier never punished"). Approved plan: `~/.claude/plans/shimmering-strolling-piglet-…md` (local).

## Item 168: one subject key, and limits in the route handlers only (2026-12-10)

- **Decision:** every site limit counts a *subject*: `user:<id>` signed in, `ip:<HMAC of the /64-bucketed address>`
  signed out (`rate_limit.subject_key`; the address comes from `client_ip`, i.e. Cloudflare → nginx `X-Real-IP`
  from a private peer only; the key is its own, `sha256("site-limits-ip:" + JWT secret)`, the pattern of
  `corrections.ip_hash`). No raw address is kept, in memory or in SQLite. The development stand-in user counts by
  network. Admin is exempt from every site limit.
- **Where:** the HTTP route handlers only. `main._resolve_counted` (burst guard → resolution through `inflight`,
  shared with the page's other first request → the lot count) runs in `/api/scorecard`, `/api/scorecard/first` and
  `/api/profile/overview`, and hands its resolution to the payload (`rl=`; the Overview takes the route's resolver
  as `resolve=`, so it still runs inside that part's timing and disconnect watch) so the parcel is not resolved
  twice. `_scorecard_payload`, `_scorecard_first_payload` and `profile_parts.overview` hold no limit.
  A direct call with no `request` (chat grounding, the report, the MCP connector, tests) is never limited; those
  paths keep their own limits (chat quotas, the connector's units, the shared 60 lots).
- **Alternatives:** a middleware on the paths (rejected: it can't count after resolution, so it would count an
  address, which a script varies freely, rather than a lot); counting inside `_scorecard_payload` (rejected: it
  would limit chat, the report and the connector by the site's rule); keying signed-out visitors on the `ul_anon`
  cookie (rejected: a script drops cookies; the network is what it can't change cheaply).
- **Evidence:** `backend/tests/test_site_limits.py` `TestSubject` (no raw address in `lot_opens`, /64 grouping,
  dev user by network), `test_internal_callers_are_never_limited`, `test_the_payload_itself_holds_no_limit`.
- **Revisit if:** an office or campus behind one address meets the signed-out limit (raise `SITE_LOTS_ANON_DAY`, or
  count signed-out visitors per cookie *and* network like the chat quota); a second uvicorn worker (the in-memory
  windows would split per worker).

## Item 169: Discovery: rate limits instead of plan caps, and Pro paging capped (2026-12-10)

- **Decision:** in memory (`rate_limit.check_site_window`, one worker):
  - `GET /api/discovery/parcel` (a dot's preview): 60 a minute and 200 an hour per subject, 429
    `{error: "too_many_previews", retry_after_s}` + `Retry-After`;
  - `POST /api/discovery/search` and `/search/pins` together: **120 a minute**, 429 `too_many_searches`;
  - Pro `offset` past 10,000 = 400 `offset_too_large` (`api.MAX_OFFSET`; the export is the way past it), and the
    page that reaches it has no `nextOffset`, so the list never asks for a 400.
  - Everything free stays as it was: every dot, every preview, `includePins`, `includeMatchIds`, pins keep `upside`.
  - The page: a preview refused says "Too many previews for now. Try again in a few minutes." (es-MX "Demasiadas
    vistas previas por ahora. Inténtelo de nuevo en unos minutos.") in the lot card, the phone sheet and the
    Profile map's card (`DiscoveryOutlineLookup` status `limited`); the map and the list keep working.
- **Change from the approved plan:** the plan said 60 searches a minute. Zoomed in after a search, the map asks
  one `/search` per settled pan (`useViewMatches`, 350 ms debounce; a request the next pan aborts has already
  reached the server), so a person panning steadily can send 40-60 a minute. 120 keeps a person clear; the data a
  script wants (a row's details) still comes only from previews, which stay at 60 a minute and 200 an hour.
- **Alternatives:** cap `includeMatchIds` / pins for free (rejected by the owner: Item 57 keeps every dot for
  free); a daily preview cap in SQLite (not now: 200 an hour already makes a 880k-lot walk take ~180 days per
  network, and a deploy resetting the hour is harmless).
- **Evidence:** `TestDiscovery` in `test_site_limits.py` (60 a minute, 200 an hour with a fake clock and its reset,
  120 searches shared by both routes, free unchanged with `upside`, offset 10,000 ok / 10,001 refused, the last page
  before the cap has no next, admin exempt); `frontend/src/app/profile/siteLimits.test.tsx` (the preview line in
  both languages, a 429 read as `limited`, a 500 still `failed`).
- **Revisit if:** a real visitor meets either window (Sentry or the request log shows 429s on a normal session);
  an MCP Discovery tool is built (PRD §12 item 2 said this blocked it: it now needs its own per-call units).

## Item 170: the Profile: distinct lots a Chicago day, plus a burst guard (2026-12-10)

- **Decision:**
  - **Distinct lots** (`backend/site_limits.py`): a lot is counted once per Chicago day per subject, after
    resolution, by its PIN10, or by the point rounded to 4 decimals (~11 m) when the PIN is withheld. Opening it
    again, a unit of it (same PIN10), or its late parts costs nothing. Signed out 100 per network, signed in 300,
    Pro 1,000, admin exempt (`SITE_LOTS_ANON_DAY` / `SITE_LOTS_FREE_DAY` / `SITE_LOTS_PRO_DAY`, read per request).
    Past it, 429 `{error: "lots_per_day", limit, resets_at (next Chicago midnight), signed_in}`. An address that
    doesn't resolve, or resolves outside Chicago, counts nothing.
  - **Stored** in `lot_opens` under a `site:` subject (`lot_opens.open_site_lot`): the same daily HMAC key and 48 h
    deletion as the Deep analysis / connector counter (Item 150), but its own rows, so the 60 is untouched. No
    schema change (the subject column is free text). Account deletion drops `site:user:<id>` too.
  - **Burst:** 30 a minute per subject across the three resolving routes (a page view is two: `/first` +
    `/overview`), 120 a minute on `/api/profile/part/*` (a view is up to 7 parts), 429 `too_many_requests`.
  - **The page** (`ProfileLimited`): in place of the Profile, under the search heading, one quiet line: "You've
    looked at a lot of lots today. Try again tomorrow." Signed out (and sign-in offered), a second line: "Signing in
    raises the limit." with the site's own sign-in button. A burst says "Too many lookups in a short time. Try again
    in a minute." No upgrade pitch, no blurred page. es-MX in `usted`.
- **Alternatives:** a per-request daily cap (rejected: re-opening a lot, or a page's many requests, would spend it;
  the owner chose distinct lots); in-memory counting (rejected: a deploy would hand out a fresh allowance, the reason
  Item 150 moved to SQLite); a separate table (not needed: a subject prefix keeps the counts apart with no
  migration).
- **Numbers:** the 100/300/1,000 are the plan's. A person researching lots looks at tens a day; a script walking
  the city needs thousands. At 100 a day per network a full walk (~600k base lots) takes over 16 years.
- **Evidence:** `TestLotsPerDay` (100th passes, 101st refused, same lot and a unit of it free at the limit, a new
  Chicago day resets, each plan's limit, admin exempt, env override, the rounded point, networks and accounts apart,
  the 60-lot counter untouched, account deletion), `TestRoutes` (a page view counts one lot across all three routes,
  429s on the routes, the 30 and 120 bursts, admin skips the burst, a non-Chicago address counts nothing);
  `siteLimits.test.tsx` + `useProfileParts.test.tsx` (both messages in both languages, the sign-in nudge only signed
  out, no upgrade words, no late parts asked when limited).
- **Revisit if:** the request log shows a real visitor at the limit; offices behind one network share it; the
  late-parts burst trips on Retry storms (then exempt Retry).

## Item 171: a Walk Score daily guard (2026-12-10)

- **Decision:** before each call, `walkscore.fetch_walkscore` takes one from an atomic per-Chicago-day counter in
  `usage_counters` (subject `svc:walkscore`, the `quotas._take` upsert, `WHERE used < cap`). Past
  `WALKSCORE_DAILY_CAP` (4,500 of the key's 5,000) it raises `WalkScoreError` without asking, so the score shows
  "not checked" (Item 65), never a wrong or missing value. Every caller goes through it (the Overview, the
  Neighborhood part, chat, the report). No database (unit tests, scripts) = no counting; a cap of 0 refuses.
  `quotas.prune` drops `svc:` rows after 90 days.
- **Alternatives:** cache scores again (rejected: Walk Score's terms forbid it, Item 140); a per-visitor Walk Score
  limit (not needed: the Profile's distinct-lot limit already bounds each visitor; this guards the shared key).
- **Evidence:** `TestWalkScoreGuard` (the third call at a cap of 2 is refused and never reaches the API; the count
  resets with the Chicago day; no database counts nothing; cap 0 refuses).
- **Revisit if:** the cap is reached on a normal day (then the key needs a higher tier, or the Overview should stop
  asking on every view); Walk Score's terms change.
