from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # "production" turns on fail-closed startup checks (validate_production).
    # Development and test keep the permissive defaults below.
    environment: Literal["development", "test", "production"] = "development"

    anthropic_api_key: str = ""
    socrata_app_token: str = ""
    qdrant_url: str = "http://localhost:6333"

    router_model: str = "claude-sonnet-4-6"
    synthesizer_model: str = "claude-sonnet-4-6"
    conversation_model: str = "claude-haiku-4-5-20251001"

    router_max_tokens: int = 600
    synthesizer_max_tokens: int = 2000
    conversation_max_tokens: int = 300

    embedding_model: str = "BAAI/bge-base-en-v1.5"
    embedding_dim: int = 768
    embedding_query_prefix: str = "Represent this sentence for searching relevant passages: "

    reranker_model: str = "BAAI/bge-reranker-v2-m3"
    # OFF by default: the cross-encoder is ~40s/predict on the prod vCPUs (the
    # 2026-06-16 /api/report 504 incident) and the report path now reads the
    # precomputed zoning cache instead. Default matches prod so a fresh
    # environment can't resurrect the hang; enable explicitly for local work.
    reranker_enabled: bool = False
    reranker_candidate_count: int = 20
    reranker_weight: float = 0.2
    # Intra-op torch threads for the cross-encoder rerank. Paired with the
    # single-worker rerank executor (rerank concurrency bounded to 1 in
    # vector_search.py), this restores per-call parallelism that setting
    # threads=1 in isolation removed — the lever that made the hang WORSE on
    # 2026-06-16 because it stripped intra-op parallelism without fixing the
    # 5-way serialization. Safe now that concurrency is bounded. 0 = leave
    # torch default. Tune on the 4-vCPU prod box (2-4).
    reranker_torch_threads: int = 2

    keyword_boost_weight: float = 0.20

    # An alias, not a collection: each code vintage is its own collection
    # (municipal_code_<current_through>) and a refresh flips this alias to the new one
    # atomically (ingestion/push_index.py). code_vintage.json:collection names the target.
    qdrant_code_collection: str = "municipal_code"

    socrata_base: str = "https://data.cityofchicago.org/resource"
    dataset_crime: str = "ijzp-q8t2"
    dataset_311: str = "v6vf-nfxy"
    dataset_permits: str = "ydr8-5enu"
    # CPS attendance boundaries, school year 2025-26 (the new UI's Neighborhood tab, decision Item 102)
    dataset_cps_boundaries_es: str = "x72b-38qv"
    dataset_cps_boundaries_hs: str = "xg7c-d8rm"
    dataset_violations: str = "22u3-xenr"
    dataset_business: str = "uupf-x98q"
    dataset_vacant_buildings: str = "kc9i-wq85"
    dataset_food_inspections: str = "4ijn-s7e5"
    dataset_community_areas: str = "igwz-8jzy"

    # Cook County Socrata (datacatalog.cookcountyil.gov)
    cook_county_socrata_base: str = "https://datacatalog.cookcountyil.gov/resource"

    # City Clerk eLMS API (BETA; no key, no stated rate limit). Read by scripts and the
    # daily legislation sync only -- never on the request path (retrieval/clerk.py).
    clerk_api_base: str = "https://api.chicityclerkelms.chicago.gov"
    cook_county_socrata_token: str = ""
    dataset_ccao_characteristics: str = "x54s-btds"
    dataset_ccao_assessments: str = "uzyt-m557"
    dataset_ccao_sales: str = "wvhk-k5uv"
    dataset_ccao_parcels: str = "pabr-t5kh"
    # Cook County Address Points — authoritative address→PIN map (GIS-index-independent).
    # Used by the R7 address→PIN resolver. $limit=2 so a multi-match (≥2 distinct PINs)
    # can be detected and rejected as "not confident" rather than picked arbitrarily.
    dataset_address_points: str = "78yw-iddh"
    limit_address_points: int = 2
    # Kill-switch for the R7 address→PIN resolution step. False reverts _resolve_location
    # to the pre-R7 geocode + nearest-centroid path with no redeploy.
    address_point_resolution_enabled: bool = True
    # Cook County Assessor Parcel Addresses — a SECOND authoritative address→PIN
    # source, consulted only when Address Points (78yw-iddh) has no confident match.
    # Covers parcels absent from Address Points (e.g. 481 W Deming Pl). Carries no
    # coordinates — the caller backfills the centroid from Parcel Universe (which
    # doubles as the retired-PIN gate: a PIN with no current PU row never becomes
    # identity). The per-year rows are queried newest-first with no year equality
    # (a hard year= filter missed addresses whose rows stop earlier). limit is the
    # per-query candidate cap before the exact-component re-parse filter.
    dataset_assessor_addresses: str = "3723-97qp"
    limit_assessor_addresses: int = 50
    # Kill-switch for the assessor address→PIN fallback (step 3.5 of _resolve_location).
    # Enabled 2026-07-07 after geometric validation: 20 recovered PINs checked against
    # Census-geocoded points vs the PIN's own ptaxsim parcel polygon — every deviation
    # beyond the measured geocoder noise floor (p90 ≈ 71 m) was a multi-parcel
    # industrial campus whose county geometry sources are self-consistent; zero
    # wrong-parcel mappings found. See audits/2026-07-07_data-integrity-audit.md.
    assessor_address_resolution_enabled: bool = True
    limit_ccao_characteristics: int = 1
    limit_ccao_assessments: int = 5
    limit_ccao_sales: int = 10
    # Candidate cap for the Socrata Parcel Universe bounding-box fallback
    # (_lookup_parcel_socrata). MUST exceed the parcel count inside a _BBOX_DELTA
    # box or "pick closest" is computed over an arbitrary truncated subset that may
    # not even contain the true parcel — a correctness bug that silently resolves a
    # report to a wrong neighbor. A 220m box in dense residential holds ~500-600
    # parcels; 2000 covers that with headroom. (Condo towers can still exceed it —
    # those are inherently coord-ambiguous; the fallback logs a truncation warning.)
    limit_ccao_parcels: int = 2000

    # Census Reporter API (tract-level ACS demographics)
    census_reporter_base: str = "https://api.censusreporter.org/1.0"

    # Neighborhood domain
    dataset_demographics: str = "t68z-cikk"
    transit_search_radius_mi: float = 2.0
    walkscore_api_key: str = ""

    # Incentives domain (Chicago Data Portal)
    dataset_tif_boundaries: str = "eejr-xtfb"
    dataset_tif_financials: str = "72uz-ikdv"
    dataset_tif_fund_analysis: str = "qm7s-3ctt"
    dataset_enterprise_zones: str = "bwpt-y235"  # the map 64xf-pyvh lost its geometry (Item 64)
    dataset_sbif: str = "etqr-sz5x"
    dataset_nof_large: str = "j7ew-b73u"
    dataset_nof_small: str = "rym7-49n8"
    limit_tif_financials: int = 5
    limit_tif_fund_analysis: int = 5
    limit_grant_programs_detail: int = 15

    dataset_aro_housing: str = "s6ha-ppgi"
    limit_aro_housing: int = 20

    crime_lag_days: int = 7

    # Per-source Socrata row caps (every query must carry a $limit guard).
    limit_crime: int = 35
    limit_311: int = 200
    limit_violations: int = 200
    limit_permits_detail: int = 20
    limit_business_detail: int = 20
    limit_vacant_buildings_detail: int = 20
    limit_food_inspections_detail: int = 20

    # Map endpoint row caps (higher than chat — individual points, not aggregates).
    # These must be large enough to cover the full time_range_days window so the
    # date slider and analytics section have meaningful data. 200 crime rows in a
    # busy community area only covers ~7 days; 1000 covers ~90 days comfortably.
    limit_map_crime: int = 2500
    limit_map_311: int = 1000
    limit_map_permits: int = 500
    enable_zoning_layer: bool = True

    # How many top items each assembled summary keeps.
    top_crime_types: int = 5
    top_311_depts: int = 10
    top_311_types: int = 15
    top_permits: int = 5
    top_violations: int = 5
    top_businesses: int = 5
    top_chunks: int = 5

    data_dir: Path = PROJECT_ROOT / "ingestion" / "data"
    db_path: Path = PROJECT_ROOT / "backend" / "data" / "chicago.db"
    # The prospecting index lives on the SAME persistent volume as chicago.db (backend/data),
    # NOT in ingestion/data (which is ephemeral in the container) — so a prod-built index
    # survives redeploys instead of being wiped on the next image rebuild.
    discovery_index_path: Path = PROJECT_ROOT / "backend" / "data" / "discovery_index.db"
    # WS8 Phase 2 prototype: parcel-outline vector tiles (MBTiles) built by `backend.discovery.parcel_tiles`.
    # No file = the tile endpoint answers 404 and the Discovery map keeps its dots.
    discovery_tiles_path: Path = PROJECT_ROOT / "backend" / "data" / "parcel_tiles.mbtiles"
    # The new UI's own map tiles (Items 90+): the base from the City's streets, parks and water; official zoning.
    map_base_tiles_path: Path = PROJECT_ROOT / "backend" / "data" / "map_base.mbtiles"
    map_zoning_tiles_path: Path = PROJECT_ROOT / "backend" / "data" / "map_zoning.mbtiles"
    # Building heights for the 3D mode (Cook County 2022 LiDAR footprints, Items 105-106)
    map_buildings_tiles_path: Path = PROJECT_ROOT / "backend" / "data" / "map_buildings.mbtiles"
    # Full-precision County parcel outlines (2021) for drawing lots on the new map (Item 92).
    county_outlines_path: Path = PROJECT_ROOT / "backend" / "data" / "county_outlines_2021.db"
    # Written daily by `python -m backend.legislation.sync` (prod timer) on the same volume;
    # the app only reads it, reloading when its mtime changes.
    legislation_snapshot_path: Path = PROJECT_ROOT / "backend" / "data" / "legislation_snapshot.json"
    # WS2: rebuildable pending-matter + placement snapshot. The daily legislation sync is
    # its only writer; the Profile reader opens it read-only and never calls Clerk.
    pending_legislation_path: Path = PROJECT_ROOT / "backend" / "data" / "pending_legislation.db"

    # Written by the daily checker (`python -m backend.data_health.check --write`) on the same volume;
    # the app opens it read-only for the /health block. See deploy/README.md.
    data_health_db_path: Path = PROJECT_ROOT / "backend" / "data" / "data_health.db"
    # Written hourly by the APP (live failure counts per source, backend/data_health/live.py) and read by the
    # checker, so each container only ever writes its own file.
    data_health_live_db_path: Path = PROJECT_ROOT / "backend" / "data" / "data_health_live.db"
    # The stored ORIGINAL of each purchased report (WS6 M8): backend/data/reports/<purchase_id>/<ms>.pdf, on the
    # persistent volume. scripts/backup_db.sh archives it with the nightly database backup.
    report_store_dir: Path = PROJECT_ROOT / "backend" / "data" / "reports"
    # Written by scripts/backup_db.sh (host, as root) after each backup, into the directory that holds
    # chicago.db, so the checker container can read it without mounting /opt/urbanlayer/backups.
    backup_status_path: Path = PROJECT_ROOT / "backend" / "data" / "backup_status.json"
    # Prod sets this: a missing status file then means backups are not running, not "dev checkout".
    backup_status_required: bool = False


    ptaxsim_db_path: Path = PROJECT_ROOT / "backend" / "data" / "ptaxsim.db"
    ptaxsim_enabled: bool = True

    # Dev switch (front-end rewrite Phase 2, decision Item 81): add the per-task timing breakdown to
    # /api/scorecard as `_timings`. Ignored when environment == "production"; the log line is always written.
    profile_timings: bool = False

    upload_dir: Path = PROJECT_ROOT / "backend" / "data" / "uploads"
    upload_max_size_bytes: int = 10 * 1024 * 1024  # 10 MB
    upload_allowed_types: list[str] = [
        "image/jpeg",
        "image/png",
        "image/webp",
        "application/pdf",
    ]
    upload_max_per_message: int = 3

    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    # Auth (disabled when google_client_id is empty — local dev works without OAuth)
    google_client_id: str = ""
    google_client_secret: str = ""
    jwt_secret: str = ""
    jwt_access_token_ttl: int = 900  # 15 minutes
    jwt_refresh_token_ttl: int = 604_800  # 7 days
    auth_cookie_secure: bool = False  # True in production (HTTPS)
    frontend_url: str = "http://localhost:5173"
    # Microsoft and Apple sign-in (Phase 9, Item 121): a provider is offered only when its settings are all set.
    # Values live in the server's .env only, never in the repo.
    microsoft_client_id: str = ""
    microsoft_client_secret: str = ""
    apple_client_id: str = ""  # the Services ID
    apple_team_id: str = ""
    apple_key_id: str = ""
    apple_private_key: str = ""  # the .p8 contents (PEM), or set apple_private_key_path
    apple_private_key_path: str = ""
    # Local review only: stand-in sign-in for any provider without settings ("Local test account"). Production
    # refuses to start with it on, and it needs a localhost front-end URL.
    auth_dev_login: bool = False
    # Where providers send people back (…/api/auth/<provider>/callback). Empty = frontend_url, right for
    # production (nginx serves /api on the site); local review sets the backend's own URL.
    auth_callback_base: str = ""

    # The MCP connector (PRD claude-context/plans/2026-11-29_mcp-connector, Items 139-141+). Off by default:
    # with the flag off the `mcp` package is never imported and /mcp, /oauth/* and /.well-known/oauth-* are 404.
    mcp_enabled: bool = False
    # Account ids (users.id) allowed to connect, comma-separated. Empty = nobody, even with the flag on.
    mcp_allowed_users: str = ""
    # The site's public origin; the issuer and the resource /mcp are derived from it. Empty = frontend_url.
    mcp_public_url: str = ""
    # Client ID Metadata Document URLs we fetch, as JSON {"<client_id URL>": "<name shown on consent>"}. Empty =
    # the published defaults in backend/connector/cimd.py. An unlisted URL is refused and logged (Phase 0 records
    # what each client sends, then this list is edited on the server).
    mcp_client_ids: str = ""
    # MCP traffic's own Socrata app token (PRD §9), so abuse through MCP can't get the site's token flagged.
    # Empty = MCP falls back to the site's tokens, with a warning at startup.
    mcp_socrata_app_token: str = ""
    # Phase 0 only: adds the `size_probe` tool (filler text of a chosen length) so each client's largest accepted
    # result can be measured (PRD §11). Off by default; turn off again after Phase 0.
    mcp_size_probe: bool = False
    # Require a verified client assertion (private_key_jwt, RFC 7523) from a client whose document declares that
    # method (ChatGPT), on every token request (decision Item 148). Off: a missing assertion still works and is
    # logged `assertion=absent`. Turn on only after a real ChatGPT connect and one refresh log `assertion=verified`
    # (phase0-checklist.md). A sent assertion is always verified, whatever this says.
    mcp_require_client_auth: bool = False

    sentry_dsn: str = ""
    # Tags every event so an issue can be traced to the commit that served it and kept apart from
    # local runs. Production sets both in docker-compose.prod.yml (the release is the deployed git
    # SHA, exported by deploy/urbanlayer-deploy.sh); a local run reads "development".
    sentry_environment: str = "development"
    sentry_release: str = ""

    mapbox_token: str = ""
    vite_mapbox_token: str = ""

    # Report v2
    limit_comparable_sales: int = 10
    limit_address_permits: int = 20
    limit_address_violations: int = 20
    limit_nearby_construction: int = 20
    comparable_sales_radius_deg: float = 0.004
    nearby_construction_radius_deg: float = 0.00725
    comparable_sales_years: int = 3
    address_permits_years: int = 5
    address_violations_years: int = 5
    nearby_construction_months: int = 12
    zoning_extract_model: str = "claude-haiku-4-5-20251001"
    zoning_extract_max_tokens: int = 1500
    # WS1 M6: the daily sync reads the new district out of off-map rezoning ordinances (spends the
    # production key; off until its first live run is approved).
    ordinance_reader_enabled: bool = False
    ordinance_reader_model: str = "claude-sonnet-4-6"

    # Max concurrent PDF report renders. The memory-heavy WeasyPrint span now runs
    # in an isolated child process (backend/report_render.py); measured peak is
    # ~118 MB per render (2026-06-16 prod), so render memory itself is no longer an
    # OOM risk. Pinned to 1 because the parent still does per-request work
    # (matplotlib map generation + HTML assembly) whose glibc-retained memory crept
    # ~17 MB/render in testing; serializing keeps that growth predictable on the
    # 8 GB box (also see MALLOC_ARENA_MAX=2 in docker-compose.prod.yml). Reports are
    # paid + infrequent, so a second concurrent request simply queues.
    report_concurrency: int = 1

    # Wall-clock budget (seconds) for the isolated PDF render child. If write_pdf
    # exceeds this the parent terminates the child and the request fails cleanly,
    # rather than a hung render holding _REPORT_SEM forever. Kept under the nginx
    # /api/report proxy_read_timeout (180s) so the app errors before the proxy 504s.
    report_render_timeout_s: float = 150.0

    # Coarse virtual-memory backstop (bytes) for the render child via RLIMIT_AS.
    # NOTE: RLIMIT_AS caps *virtual* address space, which for WeasyPrint (mmapped
    # fonts/libs) runs well above its RSS — so this is deliberately generous to
    # avoid false MemoryErrors on legitimate renders. The primary OOM protection is
    # not this cap: it's the child process itself (fresh address space, fully
    # reclaimed on exit) plus oom_score_adj=1000 making the child the *preferred*
    # OOM victim. 0 disables the cap.
    report_render_rlimit_as_bytes: int = 4 * 1024 * 1024 * 1024  # 4 GiB

    # Fallback effective property-tax rate on *market value* for Chicago
    # RESIDENTIAL (assessment level 0.10) parcels, applied to derive an
    # estimated annual tax when the ptaxsim bill is unavailable (so the tax row
    # isn't all-or-nothing). ~2.1% is consistent with Cook County Treasurer /
    # Civic Federation effective-rate figures for residential Chicago and the
    # report's own mock assumption (0.0218). _resolve_market_value_and_tax
    # scales it by (assessment_level / 0.10) for non-residential classes — a
    # class-5 commercial parcel pays ~2.5× this rate. Displayed values derived
    # this way are labeled "estimated".
    report_fallback_tax_rate: float = 0.021

    # Stripe
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""
    stripe_price_id_pro_monthly: str = ""
    # Pro is $19 a month or $199 a year (Item 119); the browser sends only "month"/"year" (Item 123).
    stripe_price_id_pro_yearly: str = ""
    # Retired with the $25 report (Item 123): no new report checkout is created; kept so old settings still load.
    stripe_price_id_report: str = ""


_DEV_JWT_SECRET = "dev-insecure-key-do-not-use-in-production"


def production_config_errors(s: Settings) -> list[str]:
    """Settings that would make production fail open.

    Each of these has a convenient development default: no Google client id
    disables auth (every request becomes an admin), no JWT secret falls back to
    a key published in this repo, and no webhook secret skips Stripe signature
    checks. In production any of them is a vulnerability, so startup refuses.
    """
    errors = []
    if not s.google_client_id or not s.google_client_secret:
        errors.append("GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET must be set (otherwise auth is disabled)")
    if len(s.jwt_secret) < 32 or s.jwt_secret == _DEV_JWT_SECRET:
        errors.append("JWT_SECRET must be a random value of at least 32 characters")
    if not s.auth_cookie_secure:
        errors.append("AUTH_COOKIE_SECURE must be true")
    if not s.frontend_url.startswith("https://"):
        errors.append("FRONTEND_URL must be an https:// URL")
    if s.auth_dev_login:
        errors.append("AUTH_DEV_LOGIN must be false (it signs anyone in as a test account)")
    if s.stripe_secret_key and not s.stripe_webhook_secret:
        errors.append("STRIPE_WEBHOOK_SECRET must be set when STRIPE_SECRET_KEY is")
    return errors


def stripe_key_is_live(key: str) -> bool:
    return key.startswith(("sk_live_", "rk_live_"))


def stripe_mode_errors(s: Settings) -> list[str]:
    """Item 123: a live Stripe key outside production could charge real cards from a laptop; refuse to start."""
    if s.environment != "production" and stripe_key_is_live(s.stripe_secret_key):
        return ["STRIPE_SECRET_KEY is a live key; outside production only test keys (sk_test_) are allowed"]
    return []


def validate_production(s: Settings) -> None:
    mode_errors = stripe_mode_errors(s)
    if mode_errors:
        raise RuntimeError("Refusing to start:\n  - " + "\n  - ".join(mode_errors))
    if s.environment != "production":
        return
    errors = production_config_errors(s)
    if errors:
        raise RuntimeError("Refusing to start in production:\n  - " + "\n  - ".join(errors))


@lru_cache
def get_settings() -> Settings:
    return Settings()
