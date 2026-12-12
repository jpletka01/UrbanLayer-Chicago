# Context Docs — UrbanLayer

Load only what the current task needs. **Don't read everything.** One line per file below; the
`load-urbanlayer-context` skill maps common work-types → the exact files to open.

**Two UIs during the front-end rewrite (2026-11-07):** new UI work (`frontend/src/ui-next/`, behind `?ui=next`; since Phase 10 the only UI, renamed `frontend/src/app/` 2026-11-15) follows `guides/frontend-redesign-vision.md` and decisions Items 73+ (`decisions/2026-11_frontend-rewrite.md`): SnowUI frame, Coastal charts, black for this lot, **no satellite map**. In the list below, the Bento Pro guides, `page-design.md`, `scorecard-dashboard-model.md`, `frontend-guide.md` and the historical design docs describe **today's live UI only**.

**The definitive archive is the website About page** (`frontend/src/components/AboutPage.tsx`, ~38
sections): architecture, design decisions, and war stories in full. Files under `archive/` and `audits/`
are now short **pointers** into that record + git history — read them for the one-paragraph summary and
reusable lesson, not the full narrative.

## Core (load 1–2 for most coding tasks)
- `core/architecture.md` — RAG pipeline, domain orchestrators, vector search, key design decisions.
- `core/data-sources.md` — every dataset (Socrata, ArcGIS, external APIs), endpoint reference, PIN system.
- `core/known-issues.md` — active bugs, limitations, fragile heuristics, operational status. **Check first.**

## Guides — living (load when working in a specific area)
- `guides/backend-guide.md` — router, assembler, synthesizer, caching, HTTP clients, concurrency, testing, eval.
- `guides/frontend-guide.md` — components, design tokens, state, map system, responsive, animations.
- `guides/report.md` — **the $25 Feasibility Report** (current V6 architecture, render isolation, honesty rules, known data-blocks, QA parcels).
- `guides/zoning-cache.md` — precomputed zoning-extraction cache (reranker is out of the report path); rebuild + limits.
- `guides/source-confidence.md` — **the source confidence standard**: authority tiers, the five fields (source, date, coverage, precision, method), withhold/fade thresholds, caption rules, source ids, the "adding a figure" checklist. Read before adding or changing any displayed figure.
- `guides/data-health.md` — **the data-source registry and checker** (`backend/data_health/`): one `SourceSpec` per source, how each date is read, statuses, acks, `check --dry-run`, how to add a source. Read before adding any data source.
- `guides/code-refresh.md` — **the monthly municipal-code routine**: review what Council passed (`code_amendments.json`), when and how to ingest a new American Legal export, push the index to prod, what each red signal asks of you. Read when the reminder email arrives or before touching `ingestion/` or `backend/legislation/`.
- `guides/parcel-resolution-truth-model.md` — the canonical address→PIN contract (who may write parcel identity; approximate/nearest-unverified rules).
- `guides/scorecard-dashboard-model.md` — **HISTORICAL layout** (July 2026 dashboard model); superseded by `guides/page-design.md` for what the Profile shows and where.
- `guides/deployment.md` — server ops, `.env` template, deploy commands, monitoring, DB backups.
- `guides/ptaxsim-prod-seeding.md` — seeding the ptaxsim tax DB on prod (the "0 tax data since launch" runbook).
- `guides/auth-and-conversations.md` — Google OAuth + JWT, conversation persistence, sharing.
- `plans/2026-11-29_mcp-connector/prd.md` — **the MCP connector PRD (2026-11-29; Phase 0 merged dark 2026-11-29, PR #286)**: Pro users connect their own Claude (ChatGPT untested): five read-only tools, the result envelope, CIMD-only OAuth, limits, phases and acceptance criteria. Decisions: Items 139, 141-148 in `decisions/2026-11_mcp-connector.md`. `phase0-checklist.md` beside it = the real-client tests Jack runs on production; `private-key-jwt-plan.md` = the plan to verify ChatGPT's signed client assertion (Item 148, not built).
- `plans/2026-12-11_crime-patterns-prd.md` — **the area crime patterns PRD v2.2 (2026-12-11; specification only, no code)**: typical pattern, descriptive recent activity with a gated "unusual" label, and a conditional 28-day outlook for five defined crime categories; data limits of `ijzp-q8t2`, archive spec, exposure and boundary methods, validation gates, legal blockers. **Phase 0 closed 2026-12-12: no-go (Item 188); archive pointer `archive/2026-12-12_crime-patterns-phase0.md`.** The notes below about running the work are history. `2026-12-11_crime-patterns-phase0-prompt.md` = the next-session prompt (archiver first); `2026-12-11_crime-forecast-map-brief.md` = superseded v1. **Run the work from `guides/crime-patterns-runbook.md`** (coordinator + one session per step; status table; close-out checklist); step prompts are `plans/2026-12-11_crime-patterns-step-*-prompt.md`. Step 0.2 shipped `backend/crime_patterns/categories.py` (the versioned category rules; decision Items 180-181, Q2 by proxy in Item 185), `eval/crime_categories.py` and `eval/crime_location_proxy.py`. Step 0.3 shipped `backend/crime_patterns/exposure.py` (allocation steps, ledger, suppression rule; Item 183) and the `eval/crime_exposure/` pipeline (fetch, build, gates). Step 0.4 added `backend/crime_patterns/footprints.py` (block-footprint weights, grids, provisional bands) and `eval/crime_footprints.py` (gates B1-B2, Q1; Item 182). Step 0.5 added `backend/crime_patterns/descriptive.py` (bands, typical model, persistence and anomaly rules) and `eval/crime_descriptive.py` (resolution choice, D1-D3, S1, A1-A2; Item 184). Step 0.6 added `backend/crime_patterns/forecast.py` (baselines, challengers, scoring) and `eval/crime_forecast.py` (frozen choices, sealed test; Item 186). **Result: `plans/2026-12-12_crime-patterns-report-1.md` (all four readings no-go; Item 187).**
- `guides/latency-reduction.md` — Property Profile latency per task (measured 2026-11-07, Item 81; `eval/profile_latency.py`) + the 2026-06 chat pipeline perf work.

### Design system — **live site: "Bento Pro"; the rewrite: SnowUI + Items 73–80**
- `guides/frontend-rewrite-runbook.md` — **start here for the front-end rewrite (2026-11-07)**: phase status table, working rules, the end-of-milestone checklist (decisions, docs, next-phase prompt). Decisions in `decisions/2026-11_frontend-rewrite.md` (Item 73 SnowUI base, Item 74 visual system, Item 75 how it is built, 76–80 Phase 1); the approved plan is local (`plans/2026-11-07_frontend-implementation-plan.md`).
- `guides/frontend-redesign-vision.md` — **the front-end rewrite brief (governs `frontend/src/app/`, formerly `ui-next/`; Phase 1 built 2026-11-07)**: audience (builders), 11 page rules, app frame, Profile tabs, Discovery, chat, Saved, ruled-out list, data work it needs, urgent fixes, parked questions. Read before any redesign work; `page-design.md` still governs the live site until the rewrite ships.
- `guides/page-design.md` — **what a page shows and how on today's live UI (2026-11-02)**; the rewrite's rules are rewritten after the builder test (Item 75): one answer first, evidence behind the Lucide tool tray, color by role, Button vs StatusLabel, the ratcheting page budget, measured effect, file map. Checklist form = skill `page-design-rules`. Read before ANY Profile/Discovery UI change.
- `guides/bento-pro-redesign.md` — today's live-UI token system + landing (not used by the rewrite).
- `guides/bento-pro-phase3-app-surfaces.md` — Scorecard/Discovery Bento Pro surfaces (the 2026-10 Discovery redesign shipped; see `archive/2026-10-30_discovery-redesign.md`).
- `guides/dot-matrix.md` — the LED dot-matrix halftone renderer (hero skyline backdrop + reusable image→dot art + the in-browser Playwright probe workflow).
- `guides/design-system.md`, `guides/light-dark-theming.md` — **HISTORICAL** (the "Cyanotype on Vellum" palette + Space Grotesk are retired by Bento Pro). The **theming mechanics still apply**: CSS-var-backed tokens, `ThemeProvider`/`useTheme`, `system` default, mode-lock islands with `data-theme`. Read only for that mechanism or the AA-contrast reasoning.

## Property Discovery — filter/search workbench (SHIPPED, full citywide, nav-linked)
- `property-discovery/` — engineering spec (`00`–`09`, normative) + implementation record. **Start with
  `10-implementation-status.md`.** Live on prod across all 77 community areas (882,328 in-city parcels; the ~67k suburban strays of the 2026-10-01 build were pruned on prod 2026-10-30 (949,020 → 882,328 rows) with `backend/discovery/index_prune.py`; the builder fix (PR #128) keeps them out of every later rebuild; WS8 Phase 0 audit: decision Item 36). Impl:
  `backend/discovery/` + `frontend/src/discovery/`. Strategy/why: `strategy/property-discovery-filters.md`.
  (Spec drift to know: `03` says 29 filters — live is 32; wire is `{rows,total,nextOffset,gated}` + `/search/pins` + `/search/export`.)

## Strategy (load only for product/business planning)
_Private: `strategy/` is gitignored and exists only in the maintainer's local checkout (this repo is public)._
- `strategy/north-star.md` — **governing** product plan: manifesto, wedge, feature audit, phases, validation.
- `strategy/2026-07-05_growth-strategy.md` — **active** go-to-market operating guide: product-dev rules + acquisition-infrastructure P0s (attribution, funnel events, SEO surface, email capture, privacy policy), channel plan (interviews → community → launch moments → programmatic SEO → paid), visitor-intelligence data model, feedback engine (feature-ask ledger, 3+ rule), weekly cadence + 30/60/90 + decision gate.
- `strategy/product-coherence-audit.md` — the "parcel dossier machine" first-principles review (steps 1–4 all shipped); funnel map + per-surface scorecard.
- `strategy/2026-06-15_homepage-coherence-pass.md` — coherence step 4 (shipped): entry/chat-access model + reusable IA frameworks. Read before homepage/entry work.
- `strategy/phase2-interview-kit.md` — customer-validation interview kit (recruiting, script, observation checklist).
- `strategy/competitive-analysis.md` — Chicago Cityscape comparison, data gaps, structural weaknesses.
- `strategy/product-roadmap.md` — revenue features, pricing model, personas, open questions.
- `strategy/design-guidelines.md` — hybrid dashboard+chat model, UX principles, chat-vs-tools.
- `strategy/property-discovery-filters.md` — filter/search strategy + why (the system is now shipped).
- `strategy/2026-07-02_data-expansion-candidates.md` — **live backlog** of available-but-unintegrated data, ranked (Tier 0–2; items 1–2 + appeals/ward shipped in the lot-info arc; CPS/Divvy tail remains).

## Archive & Audits (pointers — full stories on the About page)
- `decisions/*` — **engineering decision log**: one file per build arc, one section per merged PR — decision, alternatives, evidence, revisit-if (`decisions/README.md` = format). Full list in `decisions/README.md`; the largest: `2026-10_build-queue.md` (WS0/WS1/WS6/WS3 Phases 1–2, WS2 no-model phase, WS4 PR1–3, WS8 Phases 0–1, WS5 PR1–PR4, Profile redesign, decisions build, Enterprise Zone source, the honest-failure sweep; Items 1–67) and `2026-10_discovery-index.md` (Discovery index builder fixes, from PR #128). Append when an item merges.
- `archive/*` — one-paragraph markers for each shipped feature/incident (`2026-12-12_crime-patterns-phase0` [area crime patterns: all four readings no-go, closed before any launch], `2026-11-08_fema-flood-artifact` [FEMA blocks the prod server → committed Chicago NFHL copy; backend info logging; probe capped at warn], `2026-11-03_honest-failures-ws5` [failed sources say "not checked" + typical lot + RS-3 block-face rule], deployment, expansion, revenue, i18n,
  a-la-carte reports, coherence steps 1–3, selected-parcel, scorecard-ux, report-oom-reranker,
  `2026-06-report-saga` [V3→V6 + R5–R7], pin-resolution-seam, scorecard-chat-grounding, verdict-grounding-ux,
  chat-usability, lot-info-robustness, growth-instrumentation [attribution/funnel/SEO/privacy/capture +
  email/DNS setup], `2026-07-06_scorecard-usability` [class-aware tax fix (commercial eff-rate was 2.5×
  understated, incl. in the $25 report) + MiniChatDock + feedback/segment re-home + card-height fix],
  **`2026-09-08_backlog-sweep`** [publicly-exposed unauthenticated prod Qdrant CLOSED; Title 14 — the whole
  building code — finally indexed and pushed to prod; vitest wired into CI; deploy gated on non-docs
  changes; Discovery range slider, Divvy, assessor permits, FAR-normalized comps],
  **`2026-09-28_pre-share-review`** [multi-lens review → PRs #24–#30: security fixes, visible bugs, lint in
  CI, EVALS.md, README, purchases-coming-soon; production server hardened via `deploy/hardening-runbook.md`],
  **`2026-10-26_ws3-map-fixes`** [coverage-safe Property Profile zoning; backend label/availability contract;
  exact intensity and semantic boundary colors; road-aware ordering; accessible On/Dim/Off, exact/withheld
  counts, confidence styling, and responsive Layers UI],
  **`2026-10-27_ws3-discovery-map`** [canonical list/map consistency; truthful unavailable/unlocated/capped
  states; render-derived Property Use/Upside keys; free/Pro linkage, theme-safe layers, and responsive key UI],
  **`2026-10-28_ws2-upcoming-zoning`** [pending Clerk snapshot; free Upcoming Zoning list; reviewed pending
  Title 17 text impacts beside current law; WS2 PR4 extraction intentionally not built],
  **`2026-10-28_ws4-official-rent`** [PR1–3: Census rent by community area/tract/bedroom (tract else PUMA) and the
  Assessor's modeled apartment income as a separate series, both committed artifacts; PR4 trends and PR5 HUD
  SAFMR still active and unapproved],
  **`2026-10-30_discovery-redesign`** [Discovery Phases 0–4: explicit "Update results", Start panel, text gate, Add filter
  menu, results column + map, phone layout; Phase 1 backend speed; Mexican-Spanish usted pass; prod index pruned
  949,020 → 882,328 rows],
  **`2026-11-02_profile-redesign`** [Profile steps 1-4 (Items 46-54, #162/#163/#174/#175/#177): nominal-value fix,
  role tokens + shape grammar, first screen + collapsed sections + Sources sheets, page budget, Lucide tool tray;
  rules live in `guides/page-design.md`; steps 5-7 open],
  **`2026-10-31_ws8-capacity-map`** [WS8 Phase 1: free "how much of what's allowed is built" Profile map, `/api/capacity-map`,
  committed commercial building-area artifact; every uncolored parcel named],
  **`2026-11-03_enterprise-zone-source`** [EZ boundaries from `bwpt-y235` after the `64xf-pyvh` map view lost its geometry;
  an empty layer reads "Not checked"; Discovery index rebuild still pending],
  **`2026-10-31_ws5-small-developer-calculators`** [606 rule in the unit yield; free "What if this were rezoned?" card;
  block-face test measured as computable; PR3 and building the block-face test still active and unapproved]).
  `archive/TEMPLATE.md` is the archivation template.
- `audits/*` — resolved point-in-time investigations, each pointing at the archive entry or living guide that
  superseded it (full-site-sweep, resolver-investigation, gis-parcel-resolution-fix, design-ux-skills-audit,
  three-page-workflow-audit, lot-coverage-benchmark, verdict-flag-signals-panel-diff).

## Keeping Docs Current
After shipping, update the relevant **living** doc: backend modules → `backend/CLAUDE.md`; frontend →
`frontend/CLAUDE.md`; new data sources → `core/data-sources.md`; new bugs/limits → `core/known-issues.md`.
Design/token work → the Bento Pro guides. Then reflect the change in this manifest and, for durable
decisions/war stories, the About page.

## Archivation Rules
When a feature/plan/initiative is **fully shipped to production**:
1. **Create an archive pointer** using `archive/TEMPLATE.md`, named `YYYY-MM-DD_short-name.md` — one paragraph:
   what shipped, date, commit, the reusable lesson, and a link to the About page section for the full story.
2. **Strip the completed content** from active files — leave only a one-line "shipped" summary.
3. **Add/adjust the entry** in this README.
4. **Don't archive partial work** — if 3 of 5 items shipped, archive the 3, leave the 2 active.
5. **Fixed bug?** Move its `core/known-issues.md` entry into the archive pointer for the fix. No strikethrough
   "Fixed" entries left behind.
6. **The big narrative goes on the About page**, not into a long archive file — keep archive/audits as pointers.
