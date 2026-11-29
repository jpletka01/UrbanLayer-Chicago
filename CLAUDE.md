# UrbanLayer — Chicago

Parcel feasibility engine for Chicago real-estate professionals, built on RAG over the municipal code plus 25+ city/county/federal data sources. Killer query: type "1601 N Milwaukee Ave" → the parcel's full **Property Profile** (renamed from "Scorecard" 2026-07-07; es "Ficha"; route stays `/scorecard`, i18n keys stay `scorecard.*`) — zoning, overlays, incentives, taxes, comps, three scoped parcel maps — free and anonymous (~1 s cached, 15–40 s on a first lookup) — then interrogate it via chat with cited municipal code; Pro ($19/month or $199/year, Stripe, merged dark until production keys) adds questions and a Deep analysis on every lot, the free plan one (the $25 per-lot report purchase is retired, Item 123). Chat also answers parcel-less code-research and neighborhood questions (crime, 311, permits, demographics, transit) with interactive maps and clickable source citations.

## Tech Stack

| Layer | Choice |
|-------|--------|
| Backend | Python 3.11 + FastAPI, async-first |
| LLM | Claude Sonnet 4.6 (router + synthesizer), Haiku 4.5 (conversation synthesis) |
| Vector DB | Qdrant v1.9.0 (Docker), BAAI/bge-base-en-v1.5 embeddings (768-dim, local) |
| Reranker | bge-reranker-v2-m3, 20% weight blended with dense+keyword scores |
| Frontend | React + TypeScript + Vite + Tailwind v3 |
| Map | MapLibre GL over our own vector tiles (the City's streets, zoning, County lots, LiDAR buildings); no Mapbox; Satellite only as an opt-in layer (Cook County 2025 photos, Item 128) |
| Persistence | SQLite via aiosqlite (WAL mode) |
| Streaming | SSE (text/event-stream) |
| Geocoding | Census Geocoder (free) + shapely point-in-polygon |

## Common Commands

```bash
docker compose up -d qdrant
source .venv/bin/activate
uvicorn backend.main:app --reload --port 8001
cd frontend && npm run dev                        # :5173

# Restart servers (kill existing, then start fresh)
kill $(lsof -ti:8001) 2>/dev/null; uvicorn backend.main:app --reload --port 8001
kill $(lsof -ti:5173) 2>/dev/null; cd frontend && npm run dev

make setup / make test / make lint / make check     # see Makefile; `make test` = backend + eval scorers + vitest
python -m pytest backend/tests/ -q                # ~2,490 tests (66 integration); a conftest guard fails unit tests that touch the network
cd frontend && npx tsc --noEmit                   # quick type check — NOT the CI gate
cd frontend && npm run test                       # vitest (699 tests / 78 files). Runs in CI;
                                                  # a failure here blocks the deploy, same as the build.
cd frontend && npm run build                      # ⚠️ CI-PARITY GATE (run before pushing to main): tsc -b + vite build.
                                                  # CI's `test` job runs this; deploy has `needs: test`, so a build
                                                  # failure here SILENTLY SKIPS the deploy (prod stays on the old image).
                                                  # `tsc -b` enforces noUnusedLocals etc. that `tsc --noEmit` MISSES —
                                                  # an unused import passes --noEmit but fails the build/deploy (hit 2026-06-30).
cd frontend && npm run test:mobile                # phone-layout gate: Playwright overflow audit, 14 routes × 5 devices
                                                  # (360–430w). Run after layout work. `npm run test:mobile:report` = matrix.
                                                  # E2E_BASE_URL=https://urbanlayerchicago.com audits prod post-deploy.
PYTHONPATH=. python -m eval.run_eval --full http://localhost:8001 --judge
python -m eval.source_coverage --full http://localhost:8001  # data source coverage benchmark
PYTHONPATH=. python -m eval.lot_coverage --full http://localhost:8001  # lot-info field completeness across the fixed 100-address panel (eval/lot_panel.json)
PYTHONPATH=. python -m eval.capacity_coverage --index <discovery_index.db>  # WS8 Phase 0 built-vs-allowed census of a Discovery index (read-only; also eval.capacity_fallbacks / capacity_panel / capacity_verdicts; decision Item 36)

# Docker (local)
docker compose up -d                              # dev (backend + qdrant, hot-reload)
docker compose -f docker-compose.yml up           # production (all 3 services)
docker compose build backend                      # rebuild after dep changes

# Production server (ssh alias urbanlayer-prod) — live at https://urbanlayerchicago.com
ssh-add ~/.ssh/id_ed25519                         # load key (has passphrase)
ssh urbanlayer-prod                               # SSH in as jack (root login is disabled)
# Normally CI deploys on merge. Manual fallback, on the server:
sudo /usr/local/bin/urbanlayer-deploy             # ff-merge origin/main, compose up --build, health check
cd frontend && npm run sweep:live                 # after a deploy: console errors / failed requests / overflow, desktop + phone
```

## Key Conventions

- Backend port 8001, frontend dev port 5173.
- All Socrata modules (crime, 311, permits, violations, business, vacant, food_inspections, grant_programs, aro_housing) use shared `socrata_get()` with retry/backoff from `retrieval/socrata.py`.
- All ArcGIS modules follow the same spatial query pattern as `zoning.py`.
- Domain orchestrators (`property/`, `regulatory/`, `incentives/`, `neighborhood/`) run sub-queries in parallel via `asyncio.gather` with graceful degradation.
- TTLCache used for all external API queries. Clear caches between tests via autouse fixture in `conftest.py`.
- Frontend state: `useChat` hook owns SSE consumption. `App.tsx` is the state machine. Per-message context architecture (each assistant message stores its own context/plan/mapData).
- **One UI (since Phase 10, 2026-11-14, decision Item 125).** The front end is `frontend/src/app/` (renamed from `ui-next/` 2026-11-15, Item 126; there is no `?ui=` flag and no old UI). It follows `claude-context/guides/frontend-redesign-vision.md` + decisions Items 73+ in `claude-context/decisions/2026-11_frontend-rewrite.md` (runbook: `guides/frontend-rewrite-runbook.md`): SnowUI frame, Coastal chart palette, black for this lot, **no satellite by default** (an opt-in Satellite choice in the map's Layers button since Item 128), and **the Cities: Skylines map style is required** (Item 80). Light/dark/system themes (`ThemeProvider`/`useTheme`); the tokens live in `app/app.css` on `:root` and every `.ui-next` root. The Bento Pro guides, `page-design.md`, `design-system.md` and `light-dark-theming.md` are history.
- Tests: mock external APIs, mark real-API tests with `@pytest.mark.integration`.
- Env vars: `.env` (ANTHROPIC_API_KEY, SOCRATA_APP_TOKEN, WALKSCORE_API_KEY), `frontend/.env` (VITE_API_BASE, optional VITE_SENTRY_DSN / VITE_CLARITY_ID).

## Known Issues

- **Cook County GIS parcel lookup intermittent** — ArcGIS spatial index broken, queries can timeout 60s+. Socrata Parcel Universe (`pabr-t5kh`) auto-fallback in `parcels.py` resolves PIN via a **server-side distance-ordered** bbox query (no polygon geometry). The fallback is nearest-by-distance, so it can land on a *neighbor* — `/api/scorecard` treats it as identity only when it passes a reverse Address Points round-trip (`parcel_address_matches`), else withholds the PIN (`approximate`) and flags `nearest_parcel_unverified` so the UI caveats the parcel data (2026-06-21, see `archive/2026-06-21_pin-resolution-seam.md`). Diagnostic test `test_parcel_gis_diagnostic` fails loudly when GIS is down. **GIS's sqft attrs no longer matter for coverage** (2026-07-03): land area comes on-demand from ptaxsim `pin_geometry_raw`, building facts from CCAO/valuation/footprint fallbacks with per-field provenance — see `archive/2026-07-03_lot-info-robustness.md`.
- Demographics median values are estimated from bracket distributions, not pre-computed.
- Violation categories are homegrown keyword-based bucketing (18 custom categories from free-text descriptions, plus code-prefix mapping).

## Workflow Rules

- **⚠️ Pushing to `main` IS deploying.** The production server (`urbanlayer-prod` / `/opt/urbanlayer`) **auto-pulls and rebuilds on every push to `main`** — a push goes live within minutes with no manual `docker compose up`. (Verified 2026-06-11: R7 commit `a9b7e6b` auto-shipped ~12 min after push.)
- **Merge when green and done (Jack, 2026-11-29).** A PR whose required checks pass and whose work is finished is merged without asking, features and schema migrations included; then verify it live and report. Merge = deploy, so "done" means finished and verified locally, not just CI-green. Commit freely on a branch. Separate rules still hold: no Anthropic API spend during build work, and server (SSH) commands go through Jack.
- **`main` is protected (2026-09-28): every change goes through a PR** with required checks `test` + `lint` (enforced for admins; repo auto-merge is off). Follow the `ship-and-verify` skill; finish user-facing changes with the `live-site-sweep` skill; measure retrieval/prompt/data changes with the `eval-refresh` skill.
- **Production server:** hardened per `deploy/hardening-runbook.md` (origin only reachable via Cloudflare, root login off, CI deploys as a command-locked `deploy` user). `ssh urbanlayer-prod` logs in as `jack`; server commands need `sudo`.
- **Commit freely; use clear, conventional commit messages.** Branch for code work that isn't ready to ship.
- **Verify a deploy via the live API**, not just the server's git HEAD — confirm the running image actually serves the change (e.g. `curl https://urbanlayerchicago.com/api/scorecard?address=...` and check the response). The server's git tree can advance ahead of (or independently of) what the running container serves.
- **Archive completed work** — when a feature ships, follow the archivation rules in `claude-context/README.md`. Strip completed items from active docs, create archive entry, keep active files lean.

## Context Docs

Deep context lives in `claude-context/`. Read `claude-context/README.md` for a manifest
of available docs — load only what's relevant to the current task. Don't read everything.
Front-end rewrite work: `claude-context/guides/frontend-rewrite-runbook.md` first (status, rules, and the end-of-milestone checklist that writes the next phase's prompt).
