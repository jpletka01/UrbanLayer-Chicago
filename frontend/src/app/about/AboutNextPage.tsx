// /about in the new UI (Phase 10): the project record, every section's text kept as it was, in the new frame. A contents
// list beside the text on a wide screen (the section in view marked), folded under "Contents" on a phone. English only.
import { useEffect, useState, type ReactNode } from "react";
import { ChevronDown } from "lucide-react";
import { formatKitVintage } from "../../lib/kitVintage";
import { AppFrame } from "../frame/AppFrame";
import { STROKE } from "../icons";

const SECTIONS = [
  { id: "overview", title: "Project Overview" },
  { id: "architecture", title: "Architecture" },
  { id: "data-layer", title: "Data Layer" },
  { id: "document-processing", title: "Document Processing" },
  { id: "vector-search", title: "Vector Search Pipeline" },
  { id: "router", title: "LLM Router" },
  { id: "domain-orchestrators", title: "Domain Orchestrators" },
  { id: "synthesis", title: "Streaming Synthesis" },
  { id: "scorecard", title: "The Property Profile" },
  { id: "parcel-identity", title: "Parcel Identity" },
  { id: "lot-facts", title: "Lot Facts & Provenance" },
  { id: "verifiable", title: "Verifiable Answers" },
  { id: "code-currency", title: "Law Since the Code Text" },
  { id: "source-confidence", title: "Source Confidence" },
  { id: "rent-market", title: "Rent & Market Data" },
  { id: "room-to-build", title: "Room to Build" },
  { id: "report", title: "Feasibility Report (PDF)" },
  { id: "zoning-cache", title: "Zoning Cache" },
  { id: "payments", title: "Payments & Monetization" },
  { id: "deep-analysis", title: "Deep Analysis" },
  { id: "discovery", title: "Property Discovery" },
  { id: "conversation", title: "Conversation Management" },
  { id: "auth", title: "Authentication & Security" },
  { id: "rate-limiting", title: "Rate Limiting" },
  { id: "security-hardening", title: "Security & Hardening" },
  { id: "map", title: "Map & Geo Visualization" },
  { id: "one-map", title: "The One Map" },
  { id: "sidebar-cards", title: "Sidebar & Data Cards" },
  { id: "analytics", title: "Analytics" },
  { id: "usage-analytics", title: "Usage Analytics" },
  { id: "file-upload", title: "File Upload & Vision" },
  { id: "admin", title: "Admin & Observability" },
  { id: "data-health", title: "Data Health" },
  { id: "correctness", title: "Measuring Correctness" },
  { id: "eval", title: "Eval & Benchmarks" },
  { id: "infrastructure", title: "Infrastructure & Deployment" },
  { id: "frontend", title: "Frontend Architecture" },
  { id: "rewrite", title: "The Front-End Rewrite" },
  { id: "design-system", title: "Design System" },
  { id: "testing", title: "Testing" },
  { id: "build-log", title: "Build Log: October 2026" },
  { id: "build-log-november", title: "Build Log: November 2026" },
  { id: "challenges", title: "Engineering Challenges" },
  { id: "decisions", title: "Design Decisions" },
  { id: "scale", title: "At Scale" },
];

function SectionHeading({ id, children }: { id: string; children: ReactNode }) {
  return (
    <h2 id={id} className="scroll-mt-6 pb-3 pt-12 text-[1.5rem] font-semibold tracking-[-0.02em] text-nx-ink">
      {children}
    </h2>
  );
}

function Sub({ children }: { children: ReactNode }) {
  return <h3 className="mb-3 mt-8 text-[1.0625rem] font-semibold text-nx-ink">{children}</h3>;
}

function P({ children }: { children: ReactNode }) {
  return <p className="mb-4 leading-relaxed nx-muted">{children}</p>;
}

/** A dated note where a later change replaced what the section above describes. The section's own text stays as the
    project's record; the note says what replaced it and when (owner 2026-11-15). */
function SinceReplaced({ date, children }: { date: string; children: ReactNode }) {
  return (
    <p className="mb-4 rounded-xl bg-nx-block px-4 py-3 text-caption leading-relaxed" role="note">
      <span className="font-semibold text-nx-ink">Since replaced ({date}):</span> <span className="nx-muted">{children}</span>
    </p>
  );
}

function Code({ children }: { children: ReactNode }) {
  return (
    // Focusable so a keyboard can scroll it (axe: scrollable-region-focusable).
    <pre tabIndex={0} className="mb-4 overflow-x-auto rounded-xl bg-nx-block p-4 font-mono text-caption leading-relaxed">
      {children}
    </pre>
  );
}

function Accent({ children }: { children: ReactNode }) {
  return <span className="font-semibold text-nx-ink">{children}</span>;
}

function Mono({ children }: { children: ReactNode }) {
  return <code className="rounded-md bg-nx-block px-1.5 py-0.5 font-mono text-[0.8125rem] text-nx-ink">{children}</code>;
}

function TableShell({ headers, rows, wide }: { headers: string[]; rows: string[][]; wide: boolean }) {
  return (
    <div tabIndex={0} role="region" aria-label={headers.join(", ")} className="mb-4 overflow-x-auto rounded-xl ring-1 ring-inset ring-nx-ink/10">
      <table className="w-full text-caption">
        <thead className="bg-nx-block">
          <tr>
            {headers.map((h) => (
              <th key={h} className={`px-4 py-2.5 text-left font-medium text-nx-ink ${wide ? "" : "whitespace-nowrap"}`}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-nx-ink/10">
          {rows.map((row, i) => (
            <tr key={i}>
              {row.map((cell, j) => (
                <td key={j} className={`px-4 py-2.5 nx-muted ${wide ? (j === 0 ? "whitespace-nowrap font-medium" : "") : "whitespace-nowrap"}`}>{cell}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Table({ headers, rows }: { headers: string[]; rows: string[][] }) {
  return <TableShell headers={headers} rows={rows} wide={false} />;
}

function WideTable({ headers, rows }: { headers: string[]; rows: string[][] }) {
  return <TableShell headers={headers} rows={rows} wide />;
}

function Contents({ active, onPick }: { active: string; onPick: (id: string) => void }) {
  return (
    <ul className="flex flex-col">
      {SECTIONS.map((s) => (
        <li key={s.id}>
          <button
            type="button"
            onClick={() => onPick(s.id)}
            aria-current={active === s.id ? "location" : undefined}
            className={`block w-full rounded-lg px-2.5 py-1.5 text-left text-caption ${active === s.id ? "bg-nx-ink/[0.07] font-medium text-nx-ink" : "nx-muted hover:text-nx-ink"}`}
          >
            {s.title}
          </button>
        </li>
      ))}
    </ul>
  );
}

export default function AboutNextPage() {
  const [activeSection, setActiveSection] = useState("overview");
  const [tocOpen, setTocOpen] = useState(false);

  useEffect(() => {
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) setActiveSection(entry.target.id);
        }
      },
      { rootMargin: "-20% 0px -70% 0px" },
    );
    SECTIONS.forEach((s) => {
      const el = document.getElementById(s.id);
      if (el) observer.observe(el);
    });
    return () => observer.disconnect();
  }, []);

  const scrollTo = (id: string) => {
    document.getElementById(id)?.scrollIntoView({ behavior: "smooth" });
    setTocOpen(false);
  };

  return (
    <AppFrame crumbs={["About UrbanLayer"]}>
      <div className="mx-auto flex w-full max-w-[1100px] gap-8 px-4 sm:px-7" data-testid="about">
        <nav aria-label="Contents" className="sticky top-0 hidden h-dvh w-56 shrink-0 overflow-y-auto py-8 lg:block">
          <p className="mb-2 px-2.5 text-caption font-medium nx-muted">Contents</p>
          <Contents active={activeSection} onPick={scrollTo} />
        </nav>

        <article className="min-w-0 max-w-[760px] flex-1 pb-32 pt-4">
          <h1 className="pt-6 text-[1.875rem] font-semibold tracking-[-0.02em]">About UrbanLayer</h1>
          <div className="mt-4 rounded-xl bg-nx-block lg:hidden">
            <button
              type="button"
              onClick={() => setTocOpen(!tocOpen)}
              aria-expanded={tocOpen}
              className="flex w-full items-center justify-between px-3 py-2.5 text-caption touch-target"
            >
              <span><span className="nx-muted">Contents · </span>{SECTIONS.find((s) => s.id === activeSection)?.title ?? "Overview"}</span>
              <ChevronDown aria-hidden className={`h-4 w-4 transition-transform ${tocOpen ? "rotate-180" : ""}`} strokeWidth={STROKE} />
            </button>
            {tocOpen && (
              <nav aria-label="Contents" className="max-h-[60vh] overflow-y-auto px-1 pb-2">
                <Contents active={activeSection} onPick={scrollTo} />
              </nav>
            )}
          </div>

          {/* ── 1. Project Overview ── */}
          <SectionHeading id="overview">Project Overview</SectionHeading>
          <P>
            UrbanLayer is a <Accent>parcel feasibility engine</Accent> for Chicago real-estate professionals — it
            answers the question every developer, architect, and attorney asks before committing capital:{" "}
            <em>"What can I build here, and should I?"</em> Type an address and you get the parcel's
            full <Accent>Property Profile</Accent> (zoning, overlays, incentives, tax projection, comparable sales — about a second when
            cached, 15–40 seconds on a first lookup, which queries 25+ public sources);
            interrogate it via chat with cited municipal code; and buy a $25
            PDF <Accent>Development Feasibility Report</Accent>. Live at <Mono>urbanlayerchicago.com</Mono>.
          </P>
          <SinceReplaced date="November 14 and 16, 2026">
            The $25 report purchase is retired: Pro ($19 a month or $199 a year) opens the report on every lot, and a free
            account on one (decision Item 123). Since November 16, 2026 that same lot opens the Profile&rsquo;s Deep analysis
            tab: the most a builder can pay for the land, for a project they choose, from a measured new-construction sale
            price (decision Item 124). The Scorecard and the old UI this page describes in places were replaced too;
            each such section carries its own note.
          </SinceReplaced>
          <P>
            Under the hood it is a retrieval-augmented generation (RAG) system combining <Accent>25+ live
            datasets</Accent> across 5 APIs (Chicago Socrata, Cook County Socrata, ArcGIS, Census, and external
            services), <Accent>semantic search</Accent> over the entire Chicago Municipal Code (16,584
            vector-indexed chunks), and <Accent>LLM synthesis</Accent> via Claude to produce sourced, cited answers
            with interactive map visualizations. The product began as a neighborhood Q&amp;A tool and was
            deliberately refocused onto site feasibility — the engine is the same, but every surface now points at
            one workflow: <em>evaluate a parcel, then act.</em>
          </P>
          <P>
            Two complementary workflows sit on top of the engine:
          </P>
          <Table
            headers={["Workflow", "Question", "Surfaces"]}
            rows={[
              ["Evaluate (today's wedge)", "\"I found a parcel. Should I develop it?\"", "Property Profile (free hook) → Chat (cited analysis) → $25 Report (the deliverable)"],
              ["Discover (second wedge)", "\"Find me parcels worth evaluating.\"", "Property Discovery workbench (filters over ~949k parcels) → each result flows into Evaluate"],
            ]}
          />
          <P>
            The <Accent>Property Profile</Accent> is the hook: fast, free, anonymous, and <em>zero LLM cost</em> — it
            renders structured facts straight from the data layer. The <Accent>chat copilot</Accent> is the engine
            and the differentiator: an LLM router geocodes the address, resolves the parcel, and dispatches parallel
            retrieval across crime, 311, permits, violations, business licenses, zoning, regulatory overlays,
            incentive programs, property records, demographics, and transit — synthesizing a cited answer via
            streaming SSE in 3-8 seconds. The <Accent>$25 PDF report</Accent> is the wedge: a tangible deliverable
            that proves the value of every underlying system in one artifact.
          </P>
          <P>
            Four <Accent>domain orchestrators</Accent> extend beyond basic API queries: Property (parcel → assessment → sales → tax
            estimation), Regulatory (22 ArcGIS overlay layers + FEMA flood + EPA brownfields), Incentives (TIF
            financials + Enterprise/Opportunity Zones + grant programs), and Neighborhood (demographics + transit
            proximity + Walk Score). Each runs sub-queries in parallel with graceful degradation when external
            services are unavailable.
          </P>
          <P>
            What makes this different from querying APIs directly: the system resolves an address to an authoritative
            14-digit parcel PIN, fetches from multiple datasets concurrently behind a concurrency semaphore, applies
            domain-specific aggregation and capping, computes analytics, routes through workflow-aware orchestrators,
            and uses an LLM to synthesize a human-readable answer that cites its sources. A user would need to
            make 15+ API calls across 5 services, understand SoQL and ArcGIS query syntax, cross-reference zoning
            codes, and interpret Cook County parcel data to replicate one query.
          </P>

          {/* ── 2. Architecture ── */}
          <SectionHeading id="architecture">Architecture</SectionHeading>
          <P>
            Multi-layer RAG architecture with domain orchestrators. Each layer serves a distinct retrieval need:
            recent structured data (Socrata APIs), spatial regulatory data (ArcGIS), property records
            (Cook County), static legal text (Qdrant vector search), and natural-language reasoning (LLM synthesis).
          </P>
          <Code>{`User Message
  │
  ▼
┌───────────────────────────┐
│  Conversation Synthesis   │  Haiku — 300 tok budget
│  (multi-turn expansion)   │  Detects follow-ups, stitches context
└─────────┬─────────────────┘
          ▼
┌───────────────────────────┐
│  LLM Router               │  Sonnet — 600 tok budget
│  → RetrievalPlan JSON     │  Sources, location, intent, workflow_hint
└─────────┬─────────────────┘
          ▼
┌───────────────────────────────────────────────────────────┐
│  Parallel Retrieval — Semaphore(4) concurrent tasks       │
│  ├─ Socrata APIs (crime, 311, permits, violations,        │
│  │   business, vacant, food inspections)                  │
│  ├─ Qdrant Vector Search (16,584 chunks, bge-base)        │
│  ├─ ArcGIS Zoning (point lookup + polygon fetch)          │
│  ├─ Domain Orchestrators:                                 │
│  │   ├─ Property  (parcel → char/assess/sales/tax)        │
│  │   ├─ Regulatory (22 overlays + FEMA + EPA + ARO)       │
│  │   ├─ Incentives (TIF + EZ + OZ + grants)               │
│  │   └─ Neighborhood (demographics + transit + WalkScore) │
│  └─ Map Data (raw geo-located rows: 2500/1000/500)        │
└─────────┬─────────────────────────────────────────────────┘
          ▼
┌───────────────────────────┐
│  Context Assembly         │  Aggregation, capping, dedup
│  + Analytics              │  Month-over-month trends (text format)
└─────────┬─────────────────┘
          ▼
┌───────────────────────────┐
│  Streaming Synthesis      │  Sonnet — 2000 tok budget
│  SSE: plan → context →    │  Inline citations, trend weaving
│  map_data → tokens → done │  37 synthesis rules
└───────────────────────────┘`}</Code>

          <Sub>Stack</Sub>
          <Table
            headers={["Layer", "Technology", "Rationale"]}
            rows={[
              ["Backend", "Python 3.11 + FastAPI", "Async-first, SSE streaming, OpenAPI for free"],
              ["LLM", "Claude Sonnet 4.6 (router + synth)", "Best tool-use and structured output reliability"],
              ["Conversation", "Claude Haiku 4.5", "Cheap multi-turn expansion (300 tok)"],
              ["Vector DB", "Qdrant v1.9.0 (Docker)", "Free, fast, metadata filtering, payload search"],
              ["Embeddings", "BAAI/bge-base-en-v1.5 (768-dim)", "Better legal text discrimination than bge-small"],
              ["Reranker", "BAAI/bge-reranker-v2-m3 (disabled in prod)", "Same family as embeddings; too slow on prod vCPUs — report now uses a precomputed zoning cache instead"],
              ["Payments", "Stripe (Checkout, Billing portal, signed webhooks)", "Pro at $19/mo or $199/yr, read from Stripe's own subscription state; no PCI surface (off until production keys)"],
              ["Streaming", "SSE (text/event-stream)", "Synthesis is 3-8s; streaming TTFT is better UX"],
              ["Persistence", "SQLite via aiosqlite (WAL), schema v20", "Single user, single writer — simplest correct solution"],
              ["Auth", "Google, Apple or Microsoft (OpenID Connect) + self-rolled JWT", "One-click sign-in, an account reached only by its sign-in identity; httpOnly cookies + CSRF double-submit"],
              ["Frontend", "React + TypeScript + Vite + Tailwind v3", "Type-safe, light/dark/system themes; the SnowUI frame, Coastal charts; Inter / JetBrains Mono"],
              ["PDF Reports", "WeasyPrint + Jinja + matplotlib", "HTML/CSS → PDF; rendered in an isolated child process"],
              ["Map", "MapLibre GL over our own vector tiles", "Open source, no map token; our own base, zoning and lot tiles in the city-builder style, 3D buildings"],
              ["Geocoding", "Census Geocoder + Shapely + Cook County Address Points", "Free, deterministic; authoritative address→PIN resolution"],
              ["Hosting", "Hetzner CX32 (Nuremberg)", "4 vCPU, 8GB RAM + 8GB swap (upgraded from CX22/4GB)"],
              ["DNS/TLS", "Cloudflare Full (Strict)", "Zero-maintenance Origin Certificate (expires 2041)"],
            ]}
          />

          {/* ── 3. Data Layer ── */}
          <SectionHeading id="data-layer">Data Layer</SectionHeading>

          <Sub>Chicago Socrata Datasets</Sub>
          <P>
            All structured city data comes from the Chicago Data Portal via SoQL queries. Each query carries a
            mandatory <Mono>$limit</Mono> guard to prevent unbounded fetches. The shared client
            in <Mono>socrata.py</Mono> enforces this — a missing limit raises <Mono>ValueError</Mono>.
            Retry logic: 3 attempts with exponential backoff (0.5s, 1s, 2s) for 5xx errors.
          </P>
          <Table
            headers={["Dataset", "ID", "Use", "Chat Limit", "Map Limit"]}
            rows={[
              ["Crimes 2001–Present", "ijzp-q8t2", "Crime patterns, arrest rates", "35", "2,500"],
              ["311 Service Requests", "v6vf-nfxy", "Quality-of-life complaints", "50", "1,000"],
              ["Building Permits", "ydr8-5enu", "Development activity, costs", "500", "500"],
              ["Building Violations", "22u3-xenr", "Property condition", "50", "—"],
              ["Business Licenses", "uupf-x98q", "Neighborhood character", "100", "—"],
              ["Vacant Buildings", "kc9i-wq85", "Abandonment, code enforcement", "20", "—"],
              ["Food Inspections", "4ijn-s7e5", "Pass/fail rates, risk levels", "20", "—"],
              ["Community Areas", "igwz-8jzy", "Address → CA polygons", "—", "—"],
              ["IUCR Codes", "c7ck-438e", "Crime code translation", "—", "—"],
            ]}
          />
          <P>
            Two separate row limits exist because the chat context needs <em>aggregated summaries</em> (top-5 crime types =
            10 tokens) while the map needs <em>individual geo-located rows</em> for plotting. Map limits (2,500 crime)
            cover ~90 days in busy community areas — the original 200-row limit only covered ~7 days.
          </P>

          <Sub>Cook County Property Data</Sub>
          <P>
            Property domain queries hit Cook County Socrata endpoints (separate from the city portal).
            PIN14 resolution via <Accent>Cook County GIS</Accent> ArcGIS service (primary) with automatic
            fallback to the <Accent>Socrata Parcel Universe</Accent> (<Mono>pabr-t5kh</Mono>) when the GIS spatial
            index is down. Once a PIN is resolved, four datasets are queried in parallel:
          </P>
          <Table
            headers={["Dataset", "Source", "Returns"]}
            rows={[
              ["Parcel Universe", "Socrata pabr-t5kh", "PIN lookup fallback, address standardization"],
              ["Characteristics", "CCAO API", "Sq ft, stories, units, bedrooms, bathrooms, age, class"],
              ["Assessments", "CCAO API", "5-year history: land, building, total assessed values"],
              ["Sales History", "CCAO API", "10 most recent sales with dates, prices, deed types"],
            ]}
          />

          <Sub>The Assessment That Was Always Zero — A Data Story</Sub>
          <P>
            Building the discovery index, a key field came back <Accent>0% populated</Accent>: total assessed value was
            null for every one of ~949k parcels, which silently disabled the entire "undervalued" recipe. The data
            existed and the join wasn't wrong in any obvious way — yet every parcel resolved to a valueless row.
          </P>
          <P>
            The cause is a Socrata semantics trap. The CCAO assessment dataset carries an in-progress current year
            whose value columns stay NULL until the assessment is mailed — and <em>Socrata omits NULL fields from its
            JSON entirely</em>. So a query ordering <Mono>year DESC</Mono> and taking the first row got the in-progress
            year, which arrived with no value columns at all. The fix requires a non-null total in the predicate
            ("the latest year that actually carries values"), taking population from 0% to 99%. The same audit confirmed
            the scorecard/report path was already safe — it iterates to the first row with a real total rather than
            grabbing the raw latest.
          </P>
          <P>
            A methodology footnote from the same effort: a 300-row <em>sample</em> reported 74% coverage of a field
            whose true coverage across the full set was 28% — sampling a skewed dataset lied by 46 points.{" "}
            <em>Measure the whole set when the cost is a one-time batch job.</em>
          </P>

          <Sub>Incentive Zone Data</Sub>
          <Table
            headers={["Dataset", "ID", "Use"]}
            rows={[
              ["TIF Boundaries", "eejr-xtfb", "Point-in-polygon TIF district membership"],
              ["TIF Financial Reports", "72uz-ikdv", "Fund balance, expenditures, tax increment by year"],
              ["Enterprise Zones", "bwpt-y235", "EZ boundary check + zone name"],
              ["SBIF Projects", "etqr-sz5x", "Small Business Improvement Fund grants by CA"],
              ["NOF Large Grants", "j7ew-b73u", "Neighborhood Opportunity Fund (large)"],
              ["NOF Small Grants", "rym7-49n8", "Neighborhood Opportunity Fund (small)"],
              ["ARO Housing", "s6ha-ppgi", "Affordable Requirements Ordinance projects by CA"],
            ]}
          />

          <Sub>External APIs & GIS Services</Sub>
          <Table
            headers={["Service", "Provider", "Use"]}
            rows={[
              ["Zoning MapServer (22 layers)", "Chicago ArcGIS", "Zone class, overlays, TOD, ADU, SSA, landmarks"],
              ["Cook County GIS Parcels", "Cook County ArcGIS", "Address → PIN14 via spatial query"],
              ["FEMA Flood Zones", "FEMA ArcGIS", "Flood zone designation, SFHA flag"],
              ["EPA Brownfields", "EPA ArcGIS", "Nearby contamination sites"],
              ["HUD Opportunity Zones", "Census tract FIPS", "OZ eligibility by tract designation"],
              ["Census Geocoder", "US Census Bureau", "Address → lat/lon (free, no key)"],
              ["FCC Census Block API", "FCC", "Lat/lon → 11-digit Census tract FIPS"],
              ["Census Reporter API", "Census Reporter", "ACS demographics by tract (income, race, age, education)"],
              ["Walk Score API", "WalkScore.com", "Walkability/transit/bike scores (0-100)"],
              ["CTA/Metra GTFS", "Local JSON", "Transit station proximity, TOD eligibility"],
            ]}
          />

          <Sub>Capped-Result Detection</Sub>
          <P>
            When <Mono>len(rows) {">="} limit</Mono>, the assembler sets <Mono>capped: true</Mono> on that summary.
            The synthesizer prompt instructs Claude to say "at least N" instead of stating N as an exact count.
            This prevents misleading statements like "50 building permits issued" when 50 is actually the query cap.
          </P>

          <Sub>ArcGIS Zoning</Sub>
          <P>
            The Socrata zoning dataset (<Mono>p8va-airx</Mono>) is non-queryable — its <Mono>.geojson</Mono> and
            JSON endpoints both return errors. Instead, the city's public ArcGIS Zoning MapServer at{" "}
            <Mono>gisapps.chicago.gov</Mono> is used. No API key required, no observed rate limit. Supports both
            point queries (resolve a lat/lon to a zone class like "RM-6") and envelope queries (fetch all
            200-600 zoning polygons for a community area's bounding box). Native SRS is EPSG:3435 (IL State Plane East),
            reprojected to WGS84 via <Mono>outSR=4326</Mono>.
          </P>

          <Sub>Geocoding</Sub>
          <P>
            Census Geocoder (free, no key, deterministic) + Shapely point-in-polygon against cached community area
            polygons. 77 community areas + 30+ hardcoded neighborhood aliases (e.g., "Wicker Park" → CA 24,
            "Boystown" → CA 6, "The Loop" → CA 32). Aliases are stable enough that hardcoding is preferable
            to a network lookup. Census tract resolution via FCC Census Block API for demographic and Opportunity
            Zone lookups.
          </P>

          {/* ── 4. Document Processing ── */}
          <SectionHeading id="document-processing">Document Processing</SectionHeading>
          <P>
            Source: <Mono>chicago-il-codes.html</Mono>, a ~100MB HTML export from American Legal Publishing
            containing the Chicago Municipal Code, including Title 14 (the building code) and Titles 16–17 (zoning). Gitignored due to size.
          </P>
          <Code>{`HTML (100MB) → parse → 9,453 sections → chunk → 16,584 chunks → embed → Qdrant
                                                                       ↓
                                                              bge-base-en-v1.5 (768-dim)
                                                              ~3 minutes with MPS acceleration`}</Code>

          <Sub>Parsing</Sub>
          <P>
            BeautifulSoup state machine tracking Title → Chapter → Article → Subarticle → Part → Section hierarchy.
            Table extraction handles colspan/rowspan and composite multi-row headers. Cross-references extracted via regex.
          </P>
          <Sub>The 8 MB That Vanished — A Parsing Story</Sub>
          <P>
            Early on, the index was quietly missing 251 sections — with no error, just absent content. The cause was a
            single malformed <Mono>&lt;div&gt;</Mono> in Title 18 of the source HTML that made lxml <em>silently</em>{" "}
            nest the trailing ~8 MB of the document — the republished Titles 16/17 "Zoning &amp; Land Use Ordinance,"
            the single most important content for a feasibility tool — inside an earlier element, where the section
            walker never reached it. The data didn't throw; it lied about its own shape.
          </P>
          <P>
            The fix sidesteps the broken markup entirely: split the file at the republication banner string and parse
            each half as its own document. The lesson — when a parser's output is suspiciously short, suspect the{" "}
            <em>input's</em> structure before your traversal logic — is the same instinct that later caught the
            null-field assessment bug.
          </P>

          <Sub>The Title That Was Parsed and Then Thrown Away — An Ingestion Story</Sub>
          <P>
            For months the corpus had no building code at all — Title 14, the rules a demolition or renovation permit
            actually turns on. The project's own notes blamed the parse regex and said a fresh HTML download was needed.
            Both were wrong: the committed HTML already contained Title 14 and the section regex already matched it.
            A <em>second, narrower</em> gate in the write path (<Mono>{"\\d+-\\d+-\\d+"}</Mono>) then rejected every section the
            parser had just found. Both now derive from a single section-id pattern, so they cannot drift apart again.
          </P>
          <P>
            Title 14 turned out to be eleven lettered volumes (14A, 14B … 14X), and the Energy Transformation Code letters
            its chapter and section segments too (<Mono>14N-C4-C402</Mono>), which also recovered 50 headings that had
            been silently missing. The corpus grew from <Accent>8,615 to 9,487 sections</Accent> and from{" "}
            <Accent>14,535 to 16,576 chunks</Accent>, purely additive. Pushing it to production surfaced three traps worth
            keeping: embedding assigns a random id per point, so re-inserting <em>duplicates</em> rather than replaces
            (116 duplicate points were created locally before this was understood — verify per-section counts, not just
            the total); the content hash omits the section title, so a heading-only fix is a silent no-op; and a code
            deploy does not update the vector store, because Qdrant lives on a persisted volume. (Those counts are from that
            earlier ingestion; the June 2026 refresh, described under Law Since the Code Text, moved the corpus to 9,453
            sections and 16,584 chunks and made the ingestion safe to run: a parse no longer writes the vintage file, and each
            vintage is its own collection behind an alias.)
          </P>

          <Sub>Chunking</Sub>
          <P>
            Section-aware chunking with hierarchical header re-duplication — every chunk includes the
            full Title → Chapter → Section breadcrumb so it's interpretable standalone. Critical for legal text
            where cross-references matter.
          </P>
          <P>
            Table-aware processing flattens tables to <Mono>Row N: header=value</Mono> format for embedding.
            Sub-header splits are deferred when the current block is under 400 chars (<Mono>TABLE_BLOCK_MIN_CHARS</Mono>),
            preventing fragmentation into ~200-char table blocks. A merge pass consolidates consecutive small
            <Mono>[TABLE]</Mono> pieces. This reduced chunk count from 14,628 to 14,535 and dropped
            17-10-0200 (parking table) from 26 to 22 chunks.
          </P>

          {/* ── 5. Vector Search Pipeline ── */}
          <SectionHeading id="vector-search">Vector Search Pipeline</SectionHeading>

          <Sub>Embedding Model Evolution</Sub>
          <Table
            headers={["Model", "Dimensions", "Context", "Issue"]}
            rows={[
              ["MiniLM-L6-v2", "384", "256 tokens", "Too short for legal text, missed long subsections"],
              ["bge-small-en-v1.5", "384", "512 tokens", "Confused similar terms across contexts (deck→canopy, bakery→shared kitchen)"],
              ["bge-base-en-v1.5", "768", "512 tokens", "Better semantic discrimination, query prefix for asymmetric retrieval"],
            ]}
          />
          <P>
            BGE query prefix (<Mono>"Represent this sentence for searching relevant passages: "</Mono>) enables
            asymmetric retrieval — documents encoded without prefix, queries with it. Cold start goes from ~5s to ~8s;
            query latency unchanged.
          </P>

          <Sub>Full Pipeline (v5)</Sub>
          <Code>{`query
  → synonym expansion (_expand_query: 11 trigger terms — ADU, loading, demolition…)
  → district code normalization (e.g. "RM5" → "RM-5")
  → prepend BGE query prefix
  → encode with bge-base (768-dim)                        [thread pool]
  → Qdrant async dense search (limit = top_k × 5, overfetch for dedup)
  → filter legend-only table chunks
  → keyword boost: combined = 0.80 × dense + 0.20 × keyword_overlap
  → cross-encoder rerank the top 20 candidates            [single-worker pool]
  → blend: final = 0.80 × norm_dense + 0.20 × norm_reranker
  → sort by blended score
  → keyword-aware per-section dedup (best chunk per section)
  → cross-reference expansion (1-hop, batched Qdrant call)
  → return top_k CodeChunks`}</Code>
          <P>
            v5 added synonym expansion, district-code normalization, keyword-aware dedup, and bumped the keyword
            weight from 0.15 to 0.20 — lifting the retrieval benchmark from 75% to{" "}
            <Accent>100% A/B (26 A, 2 B across 28 queries)</Accent>.
          </P>
          <Sub>The Reranker Incident — A Debugging Story</Sub>
          <P>
            The cross-encoder reranker is the one piece of this pipeline that is <Mono>RERANKER_ENABLED=false</Mono> in
            production — and getting there was the single hardest debugging episode in the project. It's worth telling
            in full, because the path to the fix was a chain of wrong turns.
          </P>
          <P>
            <Accent>The symptom.</Accent> One day <Mono>/api/report</Mono> started returning 504s — every report timed
            out. Property Profile and chat stayed up, so the outage was report-only. <Accent>The first wrong guess:</Accent>{" "}
            an out-of-memory kill. The box runs ML models in 8GB, the timing felt like memory pressure, so the first
            response hardened against OOM — swap was grown 2GB → 8GB and the PDF render was moved into an isolated
            child process. Sensible defense-in-depth, but it didn't fix the 504s, because memory was never the cause.
          </P>
          <P>
            <Accent>The real culprit.</Accent> The report's zoning extraction fired <em>five</em> reranked semantic
            searches in parallel, and on the production vCPUs a single reranked search took 40-60s — so the five-way
            fan-out blew straight past the nginx timeout. The obvious quick fix —
            pin <Mono>torch.set_num_threads(1)</Mono> — actually made it <em>worse</em>: it stripped intra-op
            parallelism without removing the real problem. Profiling found two compounding issues: unbounded rerank
            concurrency (the five searches each dispatched a Torch <Mono>predict()</Mono> to a shared executor and
            thrashed) and a 3× oversized batch (60 pairs reranked just to return 3). The clincher was a native run
            where swap was physically impossible and the stall <em>still</em> reproduced at 0.99× the serial floor —
            proof it was CPU serialization, not memory, all along.
          </P>
          <P>
            <Accent>The fix that wasn't enough.</Accent> A proper fix followed: rerank only the top 20 candidates,
            route every <Mono>predict()</Mono> through a single-worker executor, make the thread count configurable.
            On a dev machine the five-way path dropped from 35.7s to 12.4s. But verified <em>on the real production
            box</em>, a single 20-pair <Mono>predict()</Mono> was still ~40s and the report path ~280s ≫ the 180s
            ceiling — the bge cross-encoder is simply ~15× slower per core on these shared vCPUs than on the M4 Pro it
            was tuned on. So the fix was rolled back and the flag stayed off.
          </P>
          <P>
            <Accent>How we overcame it.</Accent> The breakthrough was reframing the problem: the report didn't need a
            faster reranker, it needed to <em>not call one</em>. The zoning extraction was moved offline into a{" "}
            <Accent>precomputed cache</Accent> (see the Zoning Cache section) — which, as a bonus, fixed a separate
            silent accuracy bug. The reranker is now out of the report path entirely; the chat pipeline falls back to
            the proven 0.80 dense + 0.20 keyword scoring. The lessons that stuck: <em>profile on the hardware you
            actually ship to</em> (the prod box behaves nothing like a laptop), and the best fix for a slow dependency
            on a hot path is sometimes to remove it from the path, not to speed it up.
          </P>

          <Sub>Score Blending Rationale</Sub>
          <P>
            <Accent>Keyword boost (0.20)</Accent>: catches exact-term relevance that embeddings miss. "Lot coverage" matching
            a chunk about lot coverage percentages instead of lot area standards. (Raised from 0.15 in v5.)
          </P>
          <P>
            <Accent>Reranker weight (0.20)</Accent>: preserves the proven dense+keyword signal while using the cross-encoder
            as refinement. Weight tuned via benchmark: 0.50 regressed <Mono>setback_single_family</Mono>, 0.35
            regressed <Mono>minimum_lot_size</Mono>, 0.20 was the sweet spot.
          </P>

          <Sub>Why MS MARCO Was Rejected</Sub>
          <P>
            <Mono>cross-encoder/ms-marco-MiniLM-L-6-v2</Mono> is trained on web search (MS MARCO = Bing queries).
            Municipal code has different relevance signals — a chunk about "home occupations" is relevant to
            "Can I run a bakery from my home?" even though it never mentions "bakery." MS MARCO over-indexes on
            keyword overlap. With MS MARCO enabled, grades dropped from A=11 to A=9 D=2 F=2. Replaced
            with <Mono>bge-reranker-v2-m3</Mono> (same BGE family as the embedding model).
          </P>

          <Sub>Why Rerank Before Dedup</Sub>
          <P>
            The v3 pipeline deduped to 20 unique sections first, then reranked those 20. This meant the reranker was
            stuck with whatever chunk the dense embedding liked most per section. The v4/v5 pipeline reranks the top
            candidates (the top 20 by combined dense+keyword score) <em>before</em> dedup, so dedup picks the
            best-scoring chunk per section after blending. This lets the reranker choose a better chunk from
            multi-part sections (e.g., selecting the chunk with "square feet" from the lot area table instead of the
            table legend). When the reranker is disabled in production, the same ordering applies to the blended
            dense+keyword score.
          </P>

          <Sub>Per-Section Deduplication</Sub>
          <P>
            Long sections like 17-2-0300 (27 chunks) and 2-44-080 (30 chunks) dominated results because multiple
            chunks embed similarly. For "affordable housing," all 5 results came from just 2 sections.
            Dedup keeps only the highest-scoring chunk per section. Overfetch bumped from 3x to 5x to compensate
            for the higher skip rate.
          </P>

          <Sub>Cross-Reference Expansion</Sub>
          <P>
            One-hop expansion: for each returned chunk, fetch referenced sections via a single batched Qdrant
            scroll request using <Mono>should</Mono> (OR) filters. Replaces up to 15 serial HTTP calls with 1.
            Cross-ref scores capped at <Mono>min(chunk.score, 0.5)</Mono> to prioritize primary results.
            Only section IDs matching <Mono>{"^\\d+[A-Za-z]?-\\d+-\\d+"}</Mono> are expanded — skips
            "Title17", "Ch.17-2", etc. Backend filters cross-refs against a cached set of known section IDs
            (scrolled from Qdrant once, ~8,600 unique sections).
          </P>

          {/* ── 6. LLM Router ── */}
          <SectionHeading id="router">LLM Router</SectionHeading>
          <P>
            Claude Sonnet produces a structured <Mono>RetrievalPlan</Mono> JSON from the user message.
            600-token budget. The system prompt embeds the full 77 community area names + 30+ aliases
            and detailed search query guidance. The router selects from 10 source tags and assigns a workflow hint
            that determines which domain orchestrators activate.
          </P>

          <Sub>Output Schema</Sub>
          <Code>{`{
  "sources": ["crime_api", "311_api", "vector_search", "property", "regulatory", ...],
  "location": {
    "raw": "1601 N Milwaukee Ave",
    "type": "address",
    "resolved_community_area": 24,
    "resolved_address": "1601 N Milwaukee Ave, Chicago, IL",
    "resolved_lat": 41.9109,
    "resolved_lon": -87.6778
  },
  "intent": "neighborhood_overview",
  "time_range_days": 90,
  "requires_disclaimer": false,
  "search_query": "zoning permitted uses residential district",
  "workflow_hint": "site_due_diligence"
}`}</Code>

          <Sub>Intent Types</Sub>
          <Table
            headers={["Intent", "Sources Triggered", "Example"]}
            rows={[
              ["neighborhood_overview", "crime + 311 + permits + vector", "\"What's happening in Wicker Park?\""],
              ["incident_lookup", "crime + vector", "\"Crime near this address?\""],
              ["legal_question", "vector_search", "\"Can I build a coach house in RS-3?\""],
              ["event_query", "permits or 311", "\"Building permits in Logan Square?\""],
              ["trend_analysis", "crime + analytics", "\"Is crime up or down?\""],
              ["clarification_needed", "none (emits question)", "No location provided"],
            ]}
          />

          <Sub>Workflow Hints</Sub>
          <P>
            Workflow hints tell the assembler which domain orchestrators to activate. The router infers
            the workflow from the user's question — "Is this site contaminated?" triggers <Mono>site_due_diligence</Mono>,
            "Can I open a restaurant here?" triggers <Mono>business_launch</Mono>.
          </P>
          <Table
            headers={["Workflow", "Orchestrators", "Example Query"]}
            rows={[
              ["site_due_diligence", "Property + Regulatory + Incentives + Neighborhood", "\"Tell me everything about this lot\""],
              ["development_feasibility", "Property (no sales) + Regulatory + Zoning + Code", "\"Can I build a 4-story here?\""],
              ["business_launch", "Zoning + Code + Business + Incentives", "\"Can I open a bakery at this address?\""],
              ["property_intelligence", "Property (deep) + Tax", "\"What's the assessment history for this PIN?\""],
              ["neighborhood_overview", "Standard + Demographics + Transit", "\"What's the vibe in Pilsen?\""],
              ["general", "Standard behavior", "Default when no specific workflow detected"],
            ]}
          />

          <Sub>Search Query Guidance</Sub>
          <P>
            The router prompt contains specific rewriting rules for the vector search query — not just for zoning
            but across the full municipal code. Examples: "Can I run a bakery from my home?" → search "home occupation
            rules"; "How tall can my fence be?" → search "accessory structures setback residential" (not just "fence").
            This is an alternative to reranking — guide the query at routing time rather than trying to fix
            retrieval after the fact.
          </P>

          <Sub>Location Resolution Chain</Sub>
          <Code>{`1. LLM parses location.resolved_community_area from message
2. Fallback: community_area_by_name() — exact match against 77 CA names + aliases
3. If type == "address": Census Geocoder → (lat, lon)
4. Shapely point-in-polygon → community area integer (1-77)
5. FCC Census Block API → 11-digit FIPS tract (for demographics + OZ)
6. Store resolved_lat/lon for ArcGIS zoning lookup + map pin`}</Code>

          {/* ── 7. Domain Orchestrators ── */}
          <SectionHeading id="domain-orchestrators">Domain Orchestrators</SectionHeading>
          <P>
            Four domain orchestrators handle complex, multi-step retrieval pipelines that go beyond simple API queries.
            Each runs sub-queries in parallel via <Mono>asyncio.gather</Mono> with graceful degradation — if the Cook
            County GIS is down, property still returns via the Socrata fallback. If FEMA returns a 500, the regulatory
            response shows "Unknown" for flood zone instead of failing the entire query.
          </P>

          <Sub>Property Orchestrator</Sub>
          <Code>{`Address → Census Geocoder → (lat, lon)
  → Cook County GIS Parcel Lookup (spatial query)
    └─ Fallback: Socrata Parcel Universe (bounding-box)
  → PIN14
  → asyncio.gather():
    ├─ Characteristics (CCAO): sq ft, stories, units, bedrooms, bath, age, class
    ├─ Assessments (CCAO): 5-year land/building/total values
    ├─ Sales History (CCAO): 10 most recent with dates, prices, deed types
    └─ Tax Estimation (PTaxSim, optional): bill breakdown by taxing agency`}</Code>
          <P>
            The Cook County GIS spatial index is intermittently broken (queries can timeout 60s+). The Socrata Parcel
            Universe fallback resolves PINs via bounding-box query without polygon geometry. Workflow-conditional:
            <Mono>development_feasibility</Mono> skips assessment and sales history to reduce response size.
          </P>

          <Sub>Regulatory Orchestrator</Sub>
          <Code>{`(lat, lon) → asyncio.gather():
  ├─ ArcGIS Zoning Overlays (22 layers):
  │   ├─ Planned Developments    ├─ Lakefront Protection
  │   ├─ Pedestrian Streets      ├─ Landmark Districts
  │   ├─ Historic Districts      ├─ Individual Landmarks
  │   ├─ National Register       ├─ Special Districts
  │   ├─ FEMA Floodplain (local) ├─ PMD SubAreas
  │   ├─ TOD (CTA)               ├─ TOD (Metra)
  │   ├─ ADU Eligible            ├─ ARO Zones
  │   └─ Special Service Areas
  ├─ FEMA Flood Zone API → zone designation, SFHA flag
  ├─ EPA Brownfields → nearby contamination sites
  └─ ARO Housing Projects → affordable units by community area`}</Code>
          <P>
            All 22 ArcGIS overlay layers are queried in a single parallel batch. Each returns ordinance numbers,
            feature names, and boundaries. The FEMA lookup is independent — the ArcGIS layer 11 provides the
            local floodplain while the FEMA API provides the federal designation. The regulatory summary assembles
            all active overlays into a structured object with a human-readable description for the synthesizer.
          </P>

          <Sub>Incentives Orchestrator</Sub>
          <Code>{`Two modes, selected by location type:

POINT-BASED (address/lat-lon):
  (lat, lon) → asyncio.gather():
    ├─ TIF district membership (point-in-polygon)
    │   └─ If in TIF: fetch financial reports (5 most recent)
    │       → Fund analysis: increment, balance, expenditures
    ├─ Enterprise Zone check (Socrata boundary query)
    ├─ Opportunity Zone check (Census tract → OZ designation)
    └─ Grant programs (SBIF + NOF by community area)

NEIGHBORHOOD-WIDE (community area name):
  community_area → asyncio.gather():
    ├─ All TIF districts overlapping the CA
    │   └─ Per-district fund analysis
    ├─ Grants by CA (SBIF + NOF large + NOF small)
    └─ EZ/OZ not applicable (no point)`}</Code>
          <P>
            TIF fund analysis interprets financial report fields: property tax increment (current and cumulative),
            fund balance, expenditure history, and net income trends. The assembler also interprets Cook County
            property class codes (6b, 6c, 7a, 7b, 7c, 8) as tax incentive classes — properties with these codes
            receive reduced assessments for commercial/industrial development.
          </P>

          <Sub>Neighborhood Orchestrator</Sub>
          <Code>{`community_area + (lat, lon) → asyncio.gather():
  ├─ Demographics (Census Reporter API via tract FIPS):
  │   Population, median income, home value, rent, age,
  │   poverty rate, unemployment, owner-occupied %, education,
  │   5-bucket distributions (age, income, race, education, transport)
  ├─ Transit Access:
  │   ├─ Nearest CTA rail station (name, distance, lines served)
  │   ├─ Nearest Metra station (name, distance, line)
  │   └─ TOD eligibility + type
  └─ Walk Score (walkability, transit score, bike score)`}</Code>
          <P>
            Demographics come from American Community Survey (ACS) 5-year estimates via Census Reporter, not
            pre-computed. Median values are estimated from bracket distributions. The system compares tract-level
            stats against county and city medians for context. Transit station data is pre-loaded from a GTFS
            extract at startup — no API call per query.
          </P>

          {/* ── 8. Streaming Synthesis ── */}
          <SectionHeading id="synthesis">Streaming Synthesis</SectionHeading>
          <P>
            Claude Sonnet with a 2,000-token budget. Streams via SSE (<Mono>text/event-stream</Mono>). Every event
            carries <Mono>t_ms</Mono> (milliseconds since request received) for per-phase latency tracking.
          </P>

          <Sub>SSE Event Types</Sub>
          <Table
            headers={["Event", "Payload", "Purpose"]}
            rows={[
              ["plan", "RetrievalPlan JSON", "Frontend shows intent, opens sidebar"],
              ["context", "ContextObject JSON", "Citation data, sidebar content, domain card data"],
              ["map_data", "MapDataResponse JSON", "Inline map data (no separate fetch)"],
              ["token", "text string", "Streaming synthesis text"],
              ["error", "error message", "The step that failed (route, retrieval, answer) or an outage"],
              ["done", "final metadata", "Attach context/plan/mapData to message; carries truncated and citation_warnings"],
            ]}
          />

          <Sub>Citation System</Sub>
          <P>
            <Accent>Code chunks</Accent> cited with <Mono>[1]</Mono>, <Mono>[2]</Mono> etc. (1-indexed
            into <Mono>context.code_chunks</Mono>). Frontend renders these as clickable <Mono>{"§ <section>"}</Mono> pills
            with hover tooltips showing section title + 150-char preview. Clicking opens the sources sidebar,
            scrolls to and auto-expands the source, plays a flash animation.
          </P>
          <P>
            <Accent>API data</Accent> cited with <Mono>[data:crime]</Mono>, <Mono>[data:311]</Mono>, etc.
            Clicking switches sidebar to the Data tab. Parcel facts cite <Mono>[data:{"<fact id>"}]</Mono>, accepted only
            when that turn actually carries a provenance entry for the fact.
          </P>
          <P>
            Citations are <Accent>checked, not trusted</Accent>: every completed answer is validated against the turn's
            own context (<Mono>citations.py</Mono>) — a <Mono>[7]</Mono> when only five code chunks were retrieved, or a{" "}
            <Mono>[data:x]</Mono> for a source that was not present, is logged and reported on the <Mono>done</Mono>{" "}
            event, and the full-pipeline eval fails the query. Before this, the UI silently dropped a fabricated marker, so it
            was invisible to users, logs and evals alike. The model also no longer writes its own links — see Verifiable
            Answers.
          </P>

          <Sub>Answers That Say When They Were Cut Off</Sub>
          <P>
            Answers have a 2,000-token ceiling. On the parcel benchmark, 6 of 7 chat answers hit it mid-sentence with no
            indication, and two lost the final question. The stream now reads the model's stop reason: on a cut-off it
            appends a localized notice and sets <Mono>truncated: true</Mono> on <Mono>done</Mono>, and the prompt
            asks for roughly 800 words, every numbered part answered in order, no closing recap. The token cap was
            deliberately <em>not</em> raised — brevity and a visible notice first, because a higher cap is a cost decision.
            Silent cut-offs went from 6 of 7 to zero; 2 of 7 still reach the ceiling, and now say so.
          </P>

          <Sub>Synthesis Rules</Sub>
          <P>
            The system prompt enforces 37 rules including: always cite inline (never end-of-message); surface 7-day crime data lag;
            use "at least N" for capped results; append legal disclaimer when <Mono>requires_disclaimer</Mono> is
            true; weave the 2-4 most notable month-over-month trends naturally; state zoning classification as a
            definitive fact with the official map URL (never invent URLs). When domain orchestrator data is present,
            additional rules activate: format property assessments as a table, describe regulatory overlays with
            practical implications, explain TIF/EZ/OZ eligibility, and note transit accessibility with TOD status.
          </P>

          <Sub>Analytics in Synthesis</Sub>
          <P>
            Month-over-month trends are formatted as human-readable text, not JSON, and appended to the user prompt.
            Example: <Mono>BATTERY: 245 (up 23%)</Mono>. This saves ~40% tokens vs a JSON structure while giving Claude
            enough information to weave trends into the narrative.
          </P>

          {/* ── The Property Profile ── */}
          <SectionHeading id="scorecard">The Property Profile</SectionHeading>
          <SinceReplaced date="July 7 and November 14, 2026">
            The Scorecard was renamed the Property Profile on July 7, 2026 (the route stays <Mono>/scorecard</Mono>). On
            November 14, 2026 the page described here (<Mono>ScorecardPage.tsx</Mono>, its hero and report offer) was
            replaced by the new UI's Profile: Overview, Build, Money, Neighborhood and History tabs over one map (a sixth, Deep
            analysis, since November 16), loaded in parts so the first screen paints before the slow sources answer (decision
            Items 89, 124 and 125; see The Front-End Rewrite).
          </SinceReplaced>
          <P>
            The Property Profile is the product's hook: type an address, get the parcel's complete structured assessment:
            about a second once an address is cached, 15–40 seconds for a first lookup while 25+ sources respond. It is <Accent>free, anonymous, and zero LLM cost</Accent> — <Mono>GET /api/scorecard</Mono> reads
            straight from the data layer and domain orchestrators, no synthesis pass. It earns the user's trust ("this
            is right") before asking for anything, then bridges into the chat (Investigate buttons) and the paid report
            (Download CTA).
          </P>
          <P>
            The page (<Mono>ScorecardPage.tsx</Mono>) accepts a parcel three ways, in precedence
            order: <Mono>?pin=</Mono> → <Mono>?address=</Mono> → <Mono>?lat=&amp;lon=</Mono>. A pin-confirmed result
            canonicalizes the URL to <Mono>?pin=&amp;address=</Mono> (the address is display-only); legacy URLs keep
            working. The hero is a display-scale address with a circled resolution badge (green check = exact, amber =
            approximate or unconfirmed, meaning on hover), an area · ward · PIN subline, a one-sentence verdict, and{" "}
            <em>one</em> action row with one filled button — the report offer, with its sample link directly beside it.
            A deterministic <Accent>verdict band</Accent> (six categories, no model) leads the page with its reasons as tags;
            a four-tile KPI strip follows (zoning/FAR, assessed value against the area median, estimated tax with its
            effective rate, comps median), then four module bands — Build, Costs, Market, Record — plus a Neighborhood
            module, each opening with a one-sentence takeaway.
          </P>
          <P>
            Three scoped maps each answer one question: <em>place</em> (satellite or streets, the parcel outline, comps and
            transit scoped to the opening viewport), <em>zoning</em> (the quilt around the parcel) and{" "}
            <em>boundaries</em> (overlay, TIF and enterprise-zone boundaries, with hover that picks every stacked layer).
            Definitions live in tooltips, never in on-page copy, and every "ask" chip opens a grounded quick-chat dock instead
            of navigating away. The whole surface is the free preview of what the $25 report contains.
          </P>

          <Sub>Marketing Copy Is a Claim Too</Sub>
          <P>
            The homepage's hero card and its "every rule, one verdict" section described 1601 N Milwaukee Ave with invented
            data: a made-up PIN, "B3-2 at FAR 1.2" (the ordinance says 2.2), a quote attributed to §17-2-0300 (the
            <em> residential</em> chapter), $8,420 in tax and "0 active overlays". The live profile, one click away, says
            otherwise — it is a landmark in a historic district and reads "Constrained upside". Both sections now use the live
            record and verbatim Title 17 text. The same audit caught the page promising "~2 seconds" when a cold lookup takes
            15–40 s and a cached one about a second. The loading state now names the address, counts elapsed seconds and says
            what a first lookup costs — it does not fake per-step progress, because the sources resolve in parallel and
            nothing is streamed. And because the profile caches are in-memory (crime and 311 live 15 minutes, and every deploy
            empties them), a warm-up script requests the three demo addresses after each deploy and a timer repeats it every
            ten minutes: measured on production, 14.8 s cold versus 0.8 s warm.
          </P>

          {/* ── Parcel Identity ── */}
          <SectionHeading id="parcel-identity">Parcel Identity</SectionHeading>
          <P>
            A feasibility tool lives or dies on resolving the <em>right</em> parcel. A wrong zoning class or a
            neighbor's tax bill destroys trust permanently — and money changes hands per parcel — so parcel identity is
            modeled explicitly with one producer, one holder, and four consumers.
          </P>
          <Code>{`Producer  → _resolve_location (backend/main.py)
              returns ResolvedLocation(lat, lon, address, pin, confidence)
              strict precedence: explicit lat/lon → supplied PIN
                → address→PIN (Cook County Address Points 78yw-iddh)
                → degraded geocode + nearest-centroid → 422
Holder    → SelectedParcel, held in SelectedParcelContext (frontend)
              select(ParcelQuery) is the ONLY write site — it calls
              /api/scorecard and commits the backend's resolved pin /
              confidence / lat / lon / address atomically
Consumers → Property Profile (renders pin + confidence badge)
              Report   (request / entitlement / purchase keyed on pin)
              Chat     (reads per-message pins as history — read-only)
              Discovery(emits ?pin= navigation intent only)`}</Code>
          <P>
            Confidence is deliberately <Accent>two-valued</Accent> — <Mono>"authoritative"</Mono> or{" "}
            <Mono>"approximate"</Mono>, no other tier. Identity is never constructed client-side from raw input, URL
            params, or a Discovery row. The invariants: no silent re-resolution when a pin is known; no fidelity
            downgrade at a handoff (never coordinates when a pin exists, never an address when either exists);
            money/entitlement keys on the pin when one exists (legacy pin-less purchases stay entitled via a 4-decimal
            coordinate match); and a pin is never shown detached from its confidence tier.
          </P>
          <Sub>The Parcel That Resolved to the Neighbor — A Correctness Story</Sub>
          <P>
            For a tool that sells a per-parcel report, resolving the <em>wrong</em> parcel isn't cosmetic — it bills
            someone for their neighbor's analysis. While the Cook County GIS spatial index is down (its broken index
            times out 60s+), a typed address resolved through a coordinate pipeline: Census geocode → nearest parcel
            centroid. A read-only audit of 111 real addresses measured how often that hit the right parcel:{" "}
            <Accent>23%</Accent>. The other ~77% weren't condo-unit ambiguity — 100% of the misses were a{" "}
            <em>different building</em> on the block.
          </P>
          <P>
            The root cause was geometric. The Census geocoder returns a <em>street-interpolated</em> point — median
            31m, p90 66m from the true parcel, offset toward the street. Chicago lots are ~7.6m wide, so 31m is about
            four lots over, and "nearest centroid" almost always snapped to a neighbor. A second bug compounded it: the
            Socrata fallback fetched only the first 20 of the 500-600 parcels in the bounding box <em>with no
            ordering</em>, so the true parcel often wasn't even a candidate.
          </P>
          <P>
            The fix abandoned coordinates for identity entirely. An address is now resolved against the authoritative
            Cook County <Accent>Address Points</Accent> dataset (<Mono>78yw-iddh</Mono>) directly to a PIN, and the
            parcel is fetched by PIN — coordinates became display-only. Exact-PIN accuracy jumped
            to <Accent>98-100%</Accent>. The sharpest lesson came from a near-miss: the dataset stores the directional
            as <Mono>"WEST"</Mono>, not <Mono>"W"</Mono>, so the natural <Mono>st_predir = 'W'</Mono> query
            matched <em>nothing</em> and would have silently shipped a no-op feature to production. It was caught only
            by probing the live dataset, not by unit tests against mocked data — <em>verify the real artifact, not your
            assumption of it.</em>
          </P>

          <Sub>The Same Bug on a Second Surface</Sub>
          <P>
            The Address Points fix landed on the Property Profile — and the chat kept the old behavior. An address typed into
            chat went through the router's Census geocode, whose street-interpolated point can sit in a neighboring parcel or
            zoning district. The parcel benchmark (see Measuring Correctness) caught it: on seven hard parcels, chat named the
            wrong zoning district on two and showed a neighbor's PIN and facts on five. A typed address in chat is now
            resolved through the same Address Points / Assessor path as the Profile and uses the parcel's own point, PIN and
            community area; if no confident parcel exists it keeps the geocode, <em>marks the result approximate, and the
            answer says so</em>. Wrong districts went from 2 to 0 and the chat's PIN matched the Profile's on 7 of 7. The
            lesson generalizes: fixing identity on one surface does not fix it on another, and only a benchmark that asks both
            the same question noticed.
          </P>
          <P>
            Two smaller identity guards came from the same review. The geocoder is national, so "1600 Pennsylvania Ave
            Washington DC" used to return a full Property Profile assembled from Chicago sources — including a brownfield
            hundreds of miles away — with a $25 report offer; the profile and report endpoints now return 422 unless the point
            is in, or within about 200 m of, a Chicago community area. And a typo in the search box ("2130 N Hoyn Ave")
            used to submit the raw text on Enter, taking 56 seconds and resolving to an unverified neighbor even while the
            dropdown showed the right address; Enter now takes the corrected suggestion when the house number matches.
          </P>

          {/* ── Lot Facts & Provenance ── */}
          <SectionHeading id="lot-facts">Lot Facts &amp; Provenance</SectionHeading>
          <P>
            The lot facts — land area, building sqft, tax bill, zoning envelope — are the product's paid core, and a
            July 2026 audit started from nothing more than a hunch that too many of them were blank. Rather than fix
            anecdotes, the first move was a <Accent>benchmark</Accent>: a frozen panel of 100 real addresses (sampled
            from Cook County Address Points, stratified across all 7 Chicago township PIN prefixes, committed to the
            repo so every run measures the same parcels) pushed through the live <Mono>/api/scorecard</Mono> surface,
            with every field classified as present, missing, or <em>legitimately absent</em> — vacant land has no
            building sqft, exempt parcels have no tax bill, and counting those as gaps would corrupt the metric. A
            sequential retry pass split true data gaps from transient API failures.
          </P>
          <P>
            The numbers were damning and precise: land and building sqft sat at <Accent>~20%</Accent> (0% outside
            residential — the only populated source was the CCAO characteristics dataset, which covers regression-class
            residential only), stories at 1% (a column-mapping bug: <Mono>char_ncu</Mono> is the <em>commercial unit
            count</em>, not stories, and <Mono>char_apts</Mono> ships decoded words like <Mono>"Two"</Mono> that an
            int-parse silently nulled), and — the sharpest finding — <Accent>production had served zero tax data since
            launch</Accent>: the 9.4 GB PTAXSIM database was optional-by-design, was never seeded on the box, and
            nothing anywhere surfaced its absence. Local ran at 100% while every real customer saw nulls.
          </P>
          <P>
            The fixes came in waves, each re-measured against the same panel. The elegant one: PTAXSIM turned out to
            ship an indexed <Mono>pin_geometry_raw</Mono> table — a WKT polygon for every parcel in the county — so
            land area is now <Accent>computed on demand from the parcel's own boundary</Accent> (equirectangular
            scaling, ~ms per lookup, no new dependency), covering every property class the assessor datasets don't.
            Building facts fill through a provenance-labeled fallback chain: CCAO characteristics → condo unit
            characteristics → the Commercial Valuation dataset (one row <em>per building</em> per economic unit — you
            sum the latest year) → city building footprints. Fallbacks never override assessor data, and every derived
            number carries its source (<Mono>land_sqft_source: "geometry"</Mono>), which the Property Profile renders as a
            muted suffix. Honest beats complete: planned developments show "Set by PD ordinance" instead of a blank
            FAR, and a failed zoning lookup now raises into a visible partial-failure instead of rendering as
            "no zoning".
          </P>
          <P>
            The same arc added fact families the product never had: per-PIN <Accent>tax exemptions</Accent> (with the
            buyer caveat — owner-occupancy exemptions don't transfer, so the listed bill understates a buyer's bill),
            <Accent> assessment appeal history</Accent> from both the Assessor and Board of Review stages plus a
            spatial neighbor aggregate ("107 appeals within a block, 38 won reductions, median −16.9%"), ward +
            alderman on the identity line, and distress/opportunity flags (city-owned land with application status,
            scofflaw list, short-term-rental opt-outs, historic tax-sale years — always dated, never dressed up as
            current distress). End state on the panel: <Accent>every critical field ≥85%, most at 100%</Accent>, and
            the benchmark stays in the repo as the regression gate for the data layer.
          </P>

          {/* ── Verifiable Answers ── */}
          <SectionHeading id="verifiable">Verifiable Answers</SectionHeading>
          <P>
            A zoning tool is only useful if you can check it, and a screening page that never says where it stops reads as a
            determination. In October 2026 the Property Profile and the chat were rebuilt around one principle: <Accent>every
            claim should be checkable, dated, and honest about its edges</Accent>. Each piece below is deterministic — no model
            decides what to cite — and each statement about the code is pinned to the ingested ordinance text by a test, so a
            wrong claim fails CI rather than shipping.
          </P>

          <Sub>A dated source for every fact</Sub>
          <P>
            <Mono>/api/scorecard</Mono> returns a <Mono>provenance</Mono> map: for the district (with the ordinance and both
            dates), each standard (with the code section it comes from and the code's current-through date), each overlay (with
            the City layer and link), the parcel identity, the land and building area (with the dataset that supplied it) and
            the code vintage. A fact that isn't present gets no entry. The benchmark counts how many stated facts carry one:
            <Accent> 46 of 46</Accent> — but only <Accent>25 of 46</Accent> carry a date the source itself gives; overlays and
            identity carry only the date we queried them, because the City's layers publish no per-feature date. Taxes,
            comparables and permits were not covered yet. The page reported the weaker number alongside the stronger one. That was the first
            pass: the Source Confidence section below describes the standard that extended an entry to every figure the Profile shows
            (about 56 per parcel) and added how far to trust each one.
          </P>

          <Sub>Click a standard, read the code</Sub>
          <P>
            Every standard on the zoning card links to the exact subsection it comes from ("§17-2-0304-A"). The click opens that
            subsection's text, the table it cites, and how current the code is — "current through …, a later amendment may not
            be reflected." The index holds whole articles (17-2-0300 is ~32,000 characters, with tables appended as blocks), so{" "}
            <Mono>GET /api/code/section/{"{id}"}</Mono> cuts the cited subsection out, re-merges tables the index had split into
            row batches, and parses the flattened "Row n: A: x; B: y" text back into columns. A missing section is a 404, never a
            guess. It reads the production index, so it needed no new data and no image change.
          </P>

          <Sub>How the address became this parcel</Sub>
          <P>
            The Profile used to show a PIN and a green check. It now says which record matched the address, lists every parcel
            the county's two address sources give for it (the used one marked), flags when the sources disagree, recognizes a
            condominium (a building PIN versus its unit PINs is not a disagreement), shows the gap between the address point and
            the parcel's center, and gives the reason when identity could not be confirmed. Running it on the seven benchmark
            parcels turned up what a single check hid: a vacant lot has no address point at all and resolves through the
            Assessor; one address maps to three parcels; for another, the county's two "authoritative" sources name{" "}
            <em>different parcels</em>; and one is a condo building with one building PIN and about fifty unit PINs. It also
            exposed a latent bug in the Assessor resolver: the portal spells one year both "2025.0" and "2025", so
            raw-text bucketing counted two years and a multi-parcel address could resolve to a single parcel with false
            confidence.
          </P>

          <Sub>Where the analysis stops</Sub>
          <P>
            Each parcel now carries notes saying where the page's analysis ends, each true and sourced. For this parcel: a
            Planned Development's numbers come from its ordinance, not the base district (with the ordinance PDF); a Chicago
            Landmark or landmark district needs the Commission on Chicago Landmarks' written approval (§2-120-740); an orange or
            red historic-survey building can have a demolition permit held up to 90 days (§14A-4-407.6); a recent rezoning may not
            be on the City's map yet; an ADU zone has limits. For every parcel: the alderman's notice role on map amendments,
            Planned Developments and special uses (§17-13); the City's 90-day map lag; the Municipal Code's current-through date;
            and that this is a screening tool — the City's Zoning Verification Letter is the official confirmation. The benchmark
            requires that each parcel carry <em>exactly</em> the notes that apply (7 of 7). Honest edges: the survey-hold note is
            unit-tested only because no benchmark parcel is rated orange or red, and the PDF report carried none of them at the time. It now carries the code-currency, passed-rezoning and landmark-designation notices (not every note).
          </P>

          <Sub>Rezoned three months ago — and the product couldn't say so</Sub>
          <P>
            One benchmark parcel had been rezoned from M1-2 to RT-4 by an ordinance passed in June 2026. The City's zoning layer
            already returns the ordinance date, the record's last-edited timestamp, and the clerk's ordinance number and link —
            and all of it was being discarded. Worse, the layer's <em>application</em> number (<Mono>23082T1</Mono>) was shown as
            "the ordinance", and the chat model read it as a year. The lookup now keeps those fields, names the application number
            for what it is, flags a district changed within 180 days, and reads the Municipal Code export's own "Current through
            Council Journal of …" header at ingestion. Every Profile carries two stamps — when this district's zoning record was
            last updated, and the date the indexed code is current through — and chat names the ordinance with its clerk link,
            says the code text may lag, and notes that the City says amendments can take up to 90 days to reach the map. The stamp
            is deliberately labelled for <em>this district's record</em>, not "the map": the layer gives per-polygon edit dates,
            not a refresh date for the whole map.
          </P>

          <Sub>Naming the overlays, and what they require</Sub>
          <P>
            The Profile used to call the 606 district "Special Districts", call any hit on the ADU layer "ADU eligible" without
            naming the zone or its limits, link nothing for a Planned Development, and describe a landmark's consequence as "expect
            design review". The City's layers carry the real names, links and limits, so they are now shown: the 606 district by name
            with its code link and its real scope (RS-3 and RT-3.5 only), the ADU zone with its annual limit and owner-occupancy
            rule, the PD's number and ordinance PDF, and the written-approval requirement for landmarks. Coach houses are "by
            right" in RT, RM and B1–C2, allowed with the zone's limits in an RS ADU-Allowed Area, and not allowed in RS outside
            one — pinned to the use tables and §17-7-0570.
          </P>

          <Sub>One helper per claim, pinned to the code</Sub>
          <P>
            The benchmark found two claims the product was getting wrong, and in both the fix was a single deterministic helper
            feeding every surface — the Profile payload, a cold chat turn, and the Profile-to-chat handoff.
          </P>
          <P>
            <Accent>The density bonus the code doesn't give.</Accent> Every transit-served parcel was told it gets "reduced parking
            minimums and a density bonus". The code gives parking relief to every district (§17-10-0102-B) but FAR, height and
            lot-area increases only to dash-3 districts (B-3, C-3, D-3), and only through a Type 1 amendment, a Planned
            Development or an ARO entitlement (§17-3-0402/0403/0408-B). The chat model had also read "B-3 and C-3 districts" as
            "B3 and C3". <Mono>tod_benefits()</Mono> now decides, pinned to the ordinance text by a test; the benchmark's
            confident-wrong count on the Profile went from 2 to 0.
          </P>
          <P>
            <Accent>The number the model recalled from memory.</Accent> The Profile never showed minimum lot area per dwelling
            unit — the number a unit count turns on — and chat filled it in from memory. On a vacant RM-4.5 lot it said 1,000 sq ft,
            FAR 2.2 and "3 units"; the zoning table says 700 sq ft, FAR 1.7 and 4 units. The zone table now rides into the model's
            context on every parcel-resolved turn, a prompt rule forbids quoting a standard that isn't in the data, and the Profile
            shows "max units by lot area" with its arithmetic ("3,191 ÷ 700 = 4.55 → 4") and an explicit label that it is
            lot-area-per-unit only, since FAR, height and parking can bind first. Not done yet: setbacks, and applying the 606
            reduction to the yield.
          </P>

          <Sub>The model does not write its own sources</Sub>
          <P>
            The benchmark's baseline chat answers carried 18 URLs; <Accent>9 were composed by the model</Accent> — American Legal
            links with made-up ids (one id cited for two different sections) and Legistar links nobody supplied. A reader who
            clicks one lands somewhere that does not say what the answer claims. Three layers now prevent that. A streaming{" "}
            <Mono>UrlGuard</Mono> drops any URL we did not supply (a link keeps its visible label); it is tested to produce
            identical output however the stream is chunked, loses nothing at end-of-stream, and cannot be stalled by a stray
            bracket. The prompt forbids writing links or a sources section. And a deterministic "Sources for the parcel data used"
            block is appended from the provenance map plus the code chunks the answer actually cited, with the code's
            current-through date. Replaying three recorded benchmark runs through the guard offline, it would have removed 10, 5 and
            1 model-written URLs and kept every URL we supplied (8, 9 and 9) — a replay, not yet a live-chat measurement. The
            guard is deliberately conservative: even a real City page the model wrote is dropped unless we supplied it.
          </P>

          <Sub>An honest absence beats a wrong number</Sub>
          <P>
            The assessor's commercial valuation keys one record to a whole "economic unit", often several PINs, and its
            building-area total was attributed to whichever member parcel was looked up. On the benchmark a 7-PIN strip center's
            43,790 sq ft landed on a 4,347 sq ft lot — "existing FAR 10.07, at the cap" — and across the 100-address panel,
            Presidential Towers' 745,629 sq ft was shown on a single lot. Area is now attributed only to a single-PIN unit or the
            unit's keypin; other members show no floor area and a note ("recorded for an N-parcel complex"), a plausibility guard
            treats an existing FAR above three times the zone cap as unknown, and a city-footprint fallback is skipped when the
            footprint exceeds the lot. The coverage metric <em>got worse by design</em>: 12 panel parcels moved from a wrongly
            attributed area to an explained absence, which the benchmark now classifies as expected-absent instead of hiding.
          </P>

          {/* ── Code Currency ── */}
          <SectionHeading id="code-currency">Law Since the Code Text</SectionHeading>
          <P>
            The Municipal Code the product reads is an export from American Legal Publishing, and the law moves faster than the
            export does: City Council meets roughly monthly, and the publisher's "current through" date trailed the Council
            Journal by about ten weeks. A zoning tool that quotes last quarter's text as if it were today's is wrong in a way it
            cannot see. In October 2026 the product was taught to <Accent>know how old its text is, say so, and close the gap
            where it can</Accent> — as one serial queue of small, separately merged and separately deployed changes.
          </P>

          <Sub>Telling users the gap exists</Sub>
          <P>
            A daily job (06:00 Chicago time, a systemd timer on the server) reads the City Clerk's legislation API and writes a
            snapshot of what Council passed after the code text's date. Every Profile, chat answer and report then says how
            current the text is and how many later amendments passed, and a section viewer says when a section it shows has been
            amended or has not been codified yet. The rule that mattered most: <Accent>never state a count — or "none" — without a
            check less than 14 days old</Accent>; a check older than 72 hours is labelled "as of" its date, and no check at all
            says "we couldn't check", not zero. Reviews of each Title 17 amendment are recorded in a committed file, so a person
            reads each ordinance before the page claims anything about it.
          </P>
          <P>
            The client for that API found its first surprises before it found any law. The plan's rule for "passed" was a status
            that starts with "Passed"; four records that end "Signed" would have been dropped, including the June 2026 omnibus
            that amends Titles 2, 14, 17 and 18. The category filter that works is a string range (equality misses subcategories;
            "startswith" and "contains" return HTTP 400), which turned the plan's 54 passed code amendments into 97. And a shared
            HTTP client bound to one event loop failed with "Event loop is closed" the second time anything reused it — the kind of
            bug a daily job would have hit at 06:00 on a day nobody was watching.
          </P>

          <Sub>Refreshing the text itself</Sub>
          <P>
            The first refresh moved the corpus from the March export to one current through June 17, 2026: 9,487 sections became
            9,453 and 16,576 chunks became 16,584 (37 sections added, 149 modified, 71 deleted). Getting there exposed that the
            ingestion pipeline was not safe to run. The "dry run" still rewrote every section file and the vintage file, so
            committing it afterwards would have claimed newer text than the vector store served. A parse is no longer an ingest:
            the vintage file is written only after the embed finishes and the collection's point count equals the chunk count; each
            vintage is its own Qdrant collection behind an alias; and a push to production copies ids and vectors, compares
            per-section chunk-hash multisets, re-verifies, and only then flips the alias atomically (about 41 seconds to upload and
            20 to verify).
          </P>
          <P>
            Three results from reading what the refresh did, rather than trusting its summary:
          </P>
          <Table
            headers={["What looked like", "What it was"]}
            rows={[
              ["A tripped safety gate: Title 13 lost all 71 sections of one chapter", "A real repeal across three chapters (shelters and assembly units), confirmed from the export's editor's notes and Council Journal citation — the gate did its job, and the earlier note had undercounted"],
              ["An amendment (the 14X heat dates) the codification check reported MISSING", "A dot-numbering rule: Title 14 indexes at the three-part section and numbers subsections after a dot, while Title 17 does not. Fixed in the overlap rule, with the four cases pinned"],
              ["An omnibus ordinance the check called codified", "Its Title 17 part was in the text; its building-code parts (Titles 14M, 14G and 14N, repealed and replaced from October 1) were not. The review file now records it as partly codified instead of letting the next run flip it"],
              ["A \"March 18\" export", "Downloaded May 28, after the gas-station amendment passed, so it already carried the new use-table row. The header lagged the contents — which is why every amendment is checked against the section text, not the date"],
              ["Titles that name sections", "Narrower than they read: one substitute doesn't touch the section its title leads with; a waste-uses ordinance is a single exemption for twenty containers. Each was read from the ordinance PDF before the review file said anything about it"],
            ]}
          />
          <P>
            One product change fell out of it: the C1 and C2 use summaries now say "no new gas stations", because those strings reach
            the zoning card and the report verbatim and had read as allowing one. The zoning cache was not rebuilt — that spends the
            production model key — because the five sections its builder reads had identical hashes in both exports; its fingerprint
            was re-stamped with the reason recorded.
          </P>

          <Sub>Law that passed after the text</Sub>
          <P>
            For the handful of ordinances that passed after June 17 and change what a page states (TOD Streets, pedestrian-street
            changes on Belmont, Clark and Lawrence, the Milwaukee Avenue strip-center exception), the product applies them ahead of
            codification, labelled as such. None of the ten PDFs has a text layer, so each was read from its scan and only the rows and
            phrases the product uses were committed as a labelled transcription; tests pin the code to it while the text lacks the
            change, and to the text once a refresh carries it. Reading changed three summaries (one title said "by right" where the
            substitute enters a special use), and testing showed a "Lawrence Pl" address matching a rule written for "Lawrence Ave"
            until the street type became part of the match. Along the way a quiet finding: the City's pedestrian-street map layer returns nothing on
            streets that have been designated for years, so its silence says nothing about whether the map has caught up.
          </P>

          <Sub>Passed, but not yet on the City map</Sub>
          <P>
            A rezoning reaches the City's zoning map weeks or months after Council passes it, and in between the Profile's district is
            the old one. The sync lists the last year's passed rezonings, asks the map whether any polygon carries each record number,
            parses the title's address ranges, and resolves them to parcels for the ones the map lacks. Eighty were off the map on the
            first run, 42 of them from a single July meeting, past the 90 days the page's own caveat promises. The wording is "a
            rezoning listing this address", never "rezoned", because an ordinance's legal description can cover part of a range.
          </P>
          <Table
            headers={["Measure", "Result"]}
            rows={[
              ["Titles that parse clean", "346 of 352 (98.3%); the six that don't are two reversed ranges, two fused numbers, a typo and a street with no type — listed, never guessed"],
              ["Backtest on 207 ordinances already on the map", "463 sampled parcels; 445 sit on a polygon carrying the ordinance (96.1%); 0 wrong-street"],
              ["Resolved to at least one parcel", "77% — the resolver only knows built addresses, so a vacant lot resolves to nothing"],
              ["A retry on the other side of the street when a range found nothing", "Tried, measured (7 of 60 on a polygon carrying the ordinance), and removed"],
            ]}
          />
          <P>
            The first production check caught something the unit tests could not: the Profile matched 6711 S Western Ave by address, not
            by its PIN, because the Profile path never set the context's parcel PIN. The tests had built their input by hand, with a PIN.
            A corner lot would have been missed. The fix sets identity from the reconciled parcel, and the lesson is in the PR: a check
            that builds its own input cannot catch an input the real path never sets.
          </P>
          <P>
            Landmark designations got their own design. The landmark layers carry a name and an address as text and no ordinance
            number, so "is it on the map yet" would have been a fuzzy match. Instead a parcel is flagged when a designation ordinance
            passed in the last 180 days lists its address (or a block it is on) and the parcel's own landmark-layer result does not
            already say landmark. The 180 days is measured: the map takes more than 90 days for some designations and had caught up on
            everything past 180. Whether the rule would flag a parcel on a listed block that falls outside a district's boundary is
            not measured.
          </P>

          <Sub>Reading the new district — built, dormant</Sub>
          <P>
            The last piece reads each off-map ordinance's PDF with the model and shows "The ordinance changes it from C2-2 to B2-5
            (read by AI from the scanned ordinance; check the PDF)". A reading is shown only when its from-district equals what the live
            map shows at the ordinance's own parcels; a mismatch shows nothing, and a failed read is retried, never stored as "no
            district". It ships switched off: building it spent no model credits, and its first live run is a production decision. The
            backtest read 30 ordinances already on the map and agreed with the map on all 30 — but those readings were made by the
            engineer, not the production model, and all were one-page typed ordinances, so the agreement log it keeps once enabled is
            the real measure. The backtest's real find was a spelling one: ordinances print "RS3", "RT4", "RM 4.5" and "RM- 4.5"
            (six of the thirty ordinances), which the first normalizer rejected.
          </P>
          <P>
            The monthly routine that keeps all of this current is a written guide, not a plan: download the new export when the
            publisher's date moves, run the parse as a dry run, read the gates, review every new Title 17 amendment, and push the new
            collection. It differs from the original plan where the real refreshes disagreed with it (finding the production vector
            store without root, not running the build that spends the key, running the free Profile kit instead of the paid chat one).
            A new registry source alarms when a Title 17 amendment waits more than 45 days for review — and it is deliberately separate
            from the code-text age alarm, which is acknowledged until December because the publisher's lag keeps it permanently red.
            On November 18 that acknowledgement was retired: the code text now warns at 180 days and alarms at 240, ages set from
            the publisher&apos;s measured lag rather than a wish, so the alarm means something again (Item 131).
          </P>

          <Sub>Proposed changes still in committee</Sub>
          <P>
            Passed law is half the picture; a builder also wants to know what Council is still considering. In late October the
            Profile learned to name pending Title 17 text amendments that would touch this lot, and the rule that mattered was
            the same one as for passed law: <Accent>relevance is a person&apos;s reading, never a title</Accent>. Of 48 pending
            Title 17 matters recorded from the Clerk, 20 ordinance PDFs were read in full (most are scans with no text layer, so
            they were read by eye, with the pages read recorded per matter). Thirteen carry an impact, and each is a committed
            entry that maps the matter to the code sections it changes, the Profile facts it touches and a deterministic
            condition (a zone pattern, an overlay, an address range). A lot is flagged only when the Profile actually shows a
            fact the amendment touches, so a fallback figure can&apos;t trigger it (Item 32).
          </P>
          <P>
            The next step, reading what a pending Type 1 rezoning proposes (the floor area, height, units and parking in the
            applicant&apos;s own filing), was built and then held back by its own test. The gate: at least 95% precision on a
            held-out set the reader had never seen, and zero wrong values. It failed twice. The first held-out run scored
            93.1%: one filing&apos;s narrative described a different property, and the scan&apos;s &ldquo;2.17&rdquo; read as
            &ldquo;217&rdquo;. A fresh set of 15 passed filings scored 96.8% with two wrong values (&ldquo;1 7 spaces&rdquo;
            read as one space, and a table&apos;s height taken over the prose). Guards added after a failure only withhold, and a
            score taken after seeing the answers is labelled post hoc by the runner itself. Both pull requests stay unmerged;
            the next attempt waits for ten new filings, sealed before the reader sees them, and a person checking the labels,
            and the rules were not relaxed to get there (Item 70). A gate that fails is the gate working.
          </P>

          {/* ── Source Confidence ── */}
          <SectionHeading id="source-confidence">Source Confidence</SectionHeading>
          <P>
            "Every claim is checkable" (above) said where a fact came from. It did not say how far to trust it, and the Profile
            printed a median rent and a tract unemployment rate in the same type as a Cook County tax record. The October 2026
            confidence standard gives every figure the product shows the same five answers — <Accent>source, date, coverage,
            precision and method</Accent> — and makes the product say less when the answers are weak. The rules live in one guide and
            one function: the backend decides whether a figure is <Mono>standard</Mono>, <Mono>low</Mono> (shown, faded, with its
            reason) or <Mono>withheld</Mono>, and the frontend, the chat and the report only print what it decided.
          </P>
          <Table
            headers={["Evidence", "Faded as low confidence", "Withheld"]}
            rows={[
              ["A sampled area figure", "Coverage under 25%, or margin of error over 30% of the estimate", "Coverage under 10%, fewer than 30 in the sample, or margin over 50%"],
              ["Comparable sales", "Fewer than 5 sales", "Fewer than 3 sales (the sales list itself always shows)"],
              ["An AI reading", "Low confidence unless a deterministic check agrees with it or measured agreement is at least 95% on at least 30 hand-checked items; always labelled as an AI reading", "—"],
              ["Our own calculation", "Labelled as such, with the weakest input it was built on", "—"],
            ]}
          />
          <P>
            These are defaults, not measurements, and the first time they met real data they moved the product. A figure that is
            captioned quietly when it is a standard official record says nothing; one that is an estimate, a calculation, an AI
            reading or a private company's index (Walk Score) says so in a short line under the number.
          </P>

          <Sub>What the audit found before any rule was applied</Sub>
          <Table
            headers={["Found", "What changed"]}
            rows={[
              ["The 2008–2012 community-area poverty and unemployment figures were still shown beside 2020–2024 tract figures", "Removed. The City dataset behind the rest has only 30 columns — population, five income brackets, age, sex, race — so community-area poverty and unemployment could only ever be empty too; eight fields went, not the plan's five"],
              ["A report block printing demographics ×100 was unreachable", "Deleted rather than fixed: dead template code is a trap that would one day print unlabelled bracket estimates in a paid report"],
              ["The opposite bug: an arrest rate (a fraction) printed unscaled as 0.1%, including in the summary later chat turns read", "Fixed in the export and the turn summary; a wrong number was being fed to the model on follow-ups"],
              ["The community-area median income is estimated from five brackets, with no margin of error", "Kept — it is the only area income figure — but captioned as exactly that, apart from the ACS 2020–2024 tract block below it"],
              ["The class-norm effective tax rate (0.21) was derived from tax year 2023", "Stated with its year; tax year 2024 gives 0.2009, about 5% lower. Not changed, because the work changed no displayed number"],
              ["Comparable sales: the plan assumed a quarter-mile search yields 5–20 sales", "On 25 production addresses the counts were 1 (nine times), 2 (six), 3 (four) and 4 (once). Fifteen of twenty medians are withheld, five faded, none standard — the comps tile reads a dash on about three parcels in four"],
              ["Comps differ between identical runs: the same address returned 2 sales in the morning and 1 in the afternoon", "Recorded: a tile near the gate can flip between a value and a dash across reloads. The gate thresholds are a one-line change if a softer rule is wanted"],
              ["The Profile never set the comp search basis, so \"widened to half a mile and five years\" could never reach the page", "The radius, window and a widened flag now ride the payload"],
            ]}
          />
          <P>
            Margins of error come from the Census response, not an assumption. A count's margin is the published one, a share's follows
            the Bureau's proportion formula, and unemployment uses the civilian labour force as its denominator (the column meanings
            were read from the live table metadata, not memory). The ACS period is read from the response, so the label updates when
            Census Reporter's "latest" moves. A suspicious result got the raw data: a tract showing poverty and unemployment both at
            exactly 9.1% looked like a copy-paste bug and was a coincidence (423 of 4,670 and 245 of 2,681).
          </P>

          <Sub>Coverage, measured</Sub>
          <P>
            A confidence audit walks a 100-address panel and checks every figure the Profile displays against its provenance entry. The
            first run found 19 gaps; every one was a displayed zero — a 0% vacancy rate and a $0 exempt assessed value are figures —
            and the audit's definition of "present" was wrong, not the builder. Entries per Profile rose from 14 to 58 locally (56 on
            production, where no flood zone came back). On the 100-address panel 4,807 of 4,807 displayed figures had an entry; on 25
            production addresses, 1,185 of 1,185, with 74 faded and 51 withheld. A second, independently written list of what a
            payload should contain checks the builder, so a figure that is forgotten in both places cannot pass.
          </P>

          <Sub>In chat: a withheld number never reaches the model</Sub>
          <P>
            Telling the model not to say a figure is weaker than not giving it one: a model that has seen "poverty 1.0%" can still say
            it. So a withheld figure is cleared from the context before it reaches the model or the sidebar, and a short plain-words
            list says what was left out and why. The clearing works on a copy, because retrieval results are cached and shared — clearing
            in place would have withheld a figure from every later answer, which a test pins. Estimates, calculations and AI readings
            are named to the model as such, and a deterministic "Sources for the data used" footer carries a period and the 90%
            margin-of-error level for every area source. What it costs: across 54 real tracts (697 figures), 77% are standard, 18%
            faded and 6% (39) withheld, concentrated in rates on small tracts — vacancy in 14 of 54, unemployment in 11. Whether those
            should be shown faded with their margin instead is an open product decision. Whether the model follows the new prompt rule
            has not been measured: that needs a live run, and build work does not spend the production key.
          </P>

          <Sub>In the report, and on every date</Sub>
          <P>
            The $25 report labels AI-read content only where it exists: the zoning cache's setbacks, uses, parking and notes are marked
            "read by AI from §17-3-0400 · not verified", while FAR and height come from the Title 17 table and carry no label. So the
            acceptance criterion "shows the AI labels" is parcel-dependent — a residential parcel shows one, a table-served exempt
            parcel none — and the report stayed honest rather than label what is not AI-read. The static eight-category sources table
            was replaced by one generated from what the report actually used (33 rows for 1601 N Milwaukee, 27 and 23 for the
            controls). Every answer, report and Profile now carries the dates of its headline facts ("Crime through Oct 14, 2026",
            "ACS (tract) 2020–2024"); a source that gives no date reads "checked" with the day we asked, never a made-up date, and a
            lint fails any year range typed into a string. One bug was visible in the output: "only 1 sales", on the Profile and in the
            report, until both got plural forms.
          </P>

          {/* ── Rent & Market Data ── */}
          <SectionHeading id="rent-market">Rent &amp; Market Data</SectionHeading>
          <P>
            The question after &ldquo;what can I build&rdquo; is &ldquo;what would it rent or sell for&rdquo;, and it&apos;s
            the easiest place to print a confident wrong number. Between October 28 and November 4, 2026 the Profile gained
            rents and sale prices one source at a time, under the confidence standard above, and the main rule was the same
            throughout: <Accent>separate series are never blended into one number</Accent>.
          </P>
          <Table
            headers={["Series", "Where it comes from", "What it refuses to do"]}
            rows={[
              ["Community-area rent", "Each tract's Census rent-bracket counts summed over the area, the median interpolated inside its bracket", "Combine medians (a median of medians means nothing); give a rent by bedroom count"],
              ["This tract's rent, and by bedrooms", "The Census's own published medians for the tract, else for its PUMA, chosen by the same rule that decides display", "Use Census Reporter's \"latest\" for a PUMA, which silently answers from the 1-year release"],
              ["The Assessor's model", "Modeled gross income per apartment per month, from the 2024 city reassessment", "Call it a market rent; give a rent per bedroom from a unit mix that carries only counts"],
              ["Voucher rent standard", "HUD's Small Area Fair Market Rent for the lot's ZIP code", "Call it CHA's payment standard, which CHA sets from it"],
              ["Rent and sale trends", "Two non-overlapping Census periods on their own tract vintages, and Assessor arm's-length sales by year", "Call a change real when it is inside the two margins; call a median of sales a price index"],
            ]}
          />
          <P>
            Rebuilt over the whole city, the summed-bracket method gives $1,441 against the Census&apos;s published $1,440. By
            bedroom count it can&apos;t be done honestly at the area level: the only table that crosses bedrooms with rent stops at
            &ldquo;$1,500 or more&rdquo;, so the 3-bedroom median sits in the open top bracket in 53 of 77 areas. The derived margin
            follows the Census Handbook&apos;s formula, which a simulation from the published bracket margins showed to be the
            cautious one (about twice as wide), and it goes through the same fade and withhold thresholds as any other margin.
            Census access had its own surprises: <Mono>api.census.gov</Mono> began refusing keyless requests during the work, and
            Census Reporter serves only its newest release, so the area figures are built offline into committed files and
            production never needs a Census key (Items 33&ndash;34).
          </P>
          <P>
            The Assessor&apos;s income model looked like 100% coverage of some areas&apos; renters until its rows were read: 300 hotel,
            motel and care-home rows carried 66,325 &ldquo;units&rdquo; (rooms and beds) and no income at all. Counting only the
            Assessor&apos;s own multifamily types fixed most of it; a share still above 100% (the Loop, 124%) is withheld as
            &ldquo;not comparable&rdquo;, since the model&apos;s universe is then not the renters&apos; (Item 35). HUD&apos;s voucher
            table answers scripts with an empty 202, so the owner copied it by hand from a browser, and the builder refuses a paste
            that is short, misaligned (rents that fall as bedrooms rise) or under 300 ZIP codes (Item 69). The trend comparison found
            West Town&apos;s rent up 31.3% between 2015&ndash;19 and 2020&ndash;24 (8.4% after Chicago inflation, a real change) and
            40 of 77 areas with no clear change at all (Item 62). The Money tab now shows the rent for this building&apos;s own unit
            size, in black like any figure for this lot.
          </P>

          {/* ── Room to Build ── */}
          <SectionHeading id="room-to-build">Room to Build</SectionHeading>
          <P>
            &ldquo;How much more could stand here&rdquo; is the zoning&apos;s allowed floor area minus what is built. Both halves
            are harder than they look, and the work started with a census instead of a feature: for which lots can the product say
            it at all (Item 36)?
          </P>
          <P>
            The unit is the lot outline, not the tax record: 23% of the city&apos;s index rows are condo units sharing one building,
            and counting rows would let one condo tower outvote a hundred houses (882,322 rows, 605,074 outlines). Each outline gets
            exactly one of twelve states in a fixed order (no zoning, planned development, condo unit, exempt, unknown land, vacant,
            apparently overbuilt, and so on), and only <Mono>computable</Mono> may carry a figure, and only from a standard-confidence
            building area. About 71% of outlines could be colored; the Profile&apos;s whole fallback chain added only about four points,
            and almost nothing for houses. The largest single reason a commercial lot stayed blank was a building total shared by
            several lots, the same &ldquo;FAR 10.07&rdquo; error the Profile already guarded against. The census also found 66,692
            index rows (7%) outside Chicago, tagged to nearby areas; they were pruned from the production index.
          </P>
          <Table
            headers={["Piece", "What it does", "Status"]}
            rows={[
              ["Capacity map (Items 39–41)", "Built vs allowed on the Profile's block, four bins on one ramp, every other state named in the key with its count; never the words \"underbuilt\" or \"soft site\"", "Retired with the old Profile (Item 125)"],
              ["The 606 rule (Item 42)", "A two-unit building in RS-3 inside the 606 district may use 1,500 sq ft of lot per unit: a second path beside the base rule, never a cap on it. The plan's formula would have cut a 7,500 sq ft lot from 3 units to 2", "Live; one field read by the Profile, chat and the report"],
              ["What if this were rezoned? (Item 43)", "The zoning table's arithmetic for the next districts up, on this lot's area; never \"you can build\" (a test reads the card's text)", "Retired with the old Profile"],
              ["The block-face test (Items 44, 67)", "RS-3's \"60% of the block face\" rule, from the code's own definition", "Live"],
              ["Typical lot here (Item 66)", "Median lot size for this exact district in this community area, shown only at 50 or more lots", "Live"],
              ["Room to build in Discovery (Item 104)", "Known for 87.3% of lots, up from none stored; a lot with no value is drawn dotted, never as low", "Live"],
              ["Built vs allowed, \"underused\" (Item 107)", "A lot called underused only when the record and the 2022 LiDAR volume both read under 25% of allowed", "Parked: zero false calls is the gate"],
            ]}
          />
          <P>
            The last row is the honest one. The owner labeled lots blind in Street View, and the first rule made 30
            &ldquo;underused&rdquo; calls of which 12 were right: six were apartment or commercial buildings the records put at
            4&ndash;23% of allowed that stand at 33&ndash;116%. A second rule, requiring the LiDAR volume to agree and nothing built
            or demolished since the 2022 flight, made 5 calls and got all 5 right, but on 64 labels. Nothing says
            &ldquo;underused&rdquo; until the remaining 127 labels are scored against a gate of zero false calls, and the work was
            parked rather than shipped on a small sample. Corrections from users (Suggest a correction, under Property Discovery)
            are the other half of the fix: about 80,000 lots carry an estimated floor area, and the people looking at a lot often
            know how many stories it has.
          </P>

          {/* ── Feasibility Report (PDF) ── */}
          <SectionHeading id="report">Development Feasibility Report (PDF)</SectionHeading>
          <SinceReplaced date="November 14 and 16, 2026">
            The $25 per-lot purchase is retired (decision Item 123). The PDF itself remains: Pro opens it on every lot, a
            signed-in free account on one lot, and earlier purchases keep their reports. Since November 16, 2026 it is the
            Deep analysis tab&rsquo;s export: the tab is the report&rsquo;s numbers worked as a land bid, with the
            builder&rsquo;s own projects and assumptions (decision Item 124).
          </SinceReplaced>
          <P>
            The $25 PDF report is the revenue wedge — the moment a professional needs a deliverable for a client,
            lender, or partner. It's priced per-unit (no subscription threshold), it demonstrates every underlying
            system in one artifact, and it markets itself ("Generated by UrbanLayer" travels to whoever receives it).
            <Mono>GET /api/report</Mono> assembles the same retrieval the Property Profile uses, then renders HTML/CSS to PDF
            via <Accent>WeasyPrint</Accent> over a Jinja template (<Mono>zoning_report.html</Mono>) with matplotlib map
            overlays.
          </P>
          <Sub>What the report contains</Sub>
          <P>
            A page-1 <Accent>Development Snapshot</Accent> decision box (lot · zone · max buildable · value · key
            constraint · approval path), a comp-implied valuation with honest data-limit handling, FAR-utilization
            framing ("existing X sf uses Y% of the FAR-allowed Z sf"), indicative unit yield from authoritative
            minimum-lot-area tables, a SIMPLE/MODERATE/COMPLEX regulatory <Accent>approval pathway</Accent>, an
            "Ownership Intelligence" read derived from sales/tax signals (Cook County doesn't expose owner names), and
            zoning/construction/comps maps with auto-scaled distance bars and reference rings. The synthesis is
            deterministic where it must be — ~29 opportunity/constraint rules, not a free-form LLM essay — so the
            numbers never contradict the tables.
          </P>
          <Sub>Render isolation</Sub>
          <P>
            WeasyPrint's <Mono>write_pdf()</Mono> runs in an <Accent>isolated child process</Accent>{" "}
            (<Mono>backend/report_render.py</Mono>): the parent spawns <Mono>python -m backend.report_render</Mono> with
            the HTML in a temp file and the PDF out. The child imports <em>only</em> WeasyPrint (~118 MB peak), not the
            FastAPI app or the ~3 GB discovery index, sets <Mono>oom_score_adj=1000</Mono>, carries a generous{" "}
            <Mono>RLIMIT_AS</Mono> backstop, and is killed by a parent wall-clock timeout → a clean 503 instead of an
            OOM-killed worker.
          </P>
          <Sub>The Crash That Only Happened in Production — A Reproducibility Story</Sub>
          <P>
            An earlier report-reliability incident was a textbook "works on my machine": reports generated fine
            locally, but the production worker kept dying under load. The first theory blamed the flaky Cook County
            GIS — but blackholing GIS locally didn't reproduce it (the Socrata fallback absorbed the failure with no
            exception; GIS only added latency), so that theory was <em>disproven</em> rather than assumed.
          </P>
          <P>
            The real causes were memory and the event loop. Each report held ~375 MB of render data (map rasters +
            WeasyPrint), and <Mono>write_pdf()</Mono> ran <em>synchronously</em> on the event loop — at completion it
            blocked <Mono>/health</Mono> for 6.4s, and three concurrent reports saturated the single worker and all
            timed out. Why it never showed locally: a 48 GB dev Mac <em>compresses</em> memory under pressure (a slow
            timeout cascade), while the 8 GB production box just <Accent>OOM-kills</Accent> the worker outright — the
            same bug with a completely different failure mode by environment.
          </P>
          <P>
            The fix bounded report generation with a <Mono>Semaphore(2)</Mono> and offloaded <Mono>write_pdf()</Mono>{" "}
            to a thread so it can't block the loop (the subprocess isolation above came later, in the reranker-era
            hardening). The lesson: a generous dev machine can <em>hide</em> a resource bug that a constrained
            production box surfaces as a hard kill — reproduce on production-like limits.
          </P>
          <Sub>Honesty over completeness</Sub>
          <P>
            Where the data is thin, the report says so rather than fabricating. Land-value ranges render only with ≥3
            land-bearing comps (condo-dense blocks rarely have them) — otherwise a labeled "Valuation Indicators"
            fallback anchors on median comp <em>sale price</em>. Tax-exempt parcels get a "Tax-Exempt (Class EX)"
            callout, not a residential comp number. The deliberate refusals (no automated pro-forma/IRR, no "PERMITTED"
            entitlement verdicts, no fabricated parcel geometry) are as much a part of the design as the features.
          </P>

          {/* ── Zoning Cache ── */}
          <SectionHeading id="zoning-cache">Zoning Cache</SectionHeading>
          <P>
            The report's AI zoning extraction was silently failing for months. Two compounding bugs: (1) semantic
            search fetched only a ~1,800-char <em>slice</em> of the ~30,000-char Title-17 bulk-standards table, so
            ~48/61 zones came back <Mono>low</Mono>/null and the report silently fell back to the deterministic table;
            and (2) Haiku wrapped its JSON in markdown fences, so a bare <Mono>json.loads()</Mono> threw at char 0 and
            was swallowed → fallback again. The reader saw correct bulk numbers (from the table) but zero AI value-add,
            with no error.
          </P>
          <P>
            The fix removes the reranker from the report path entirely. An offline build
            (<Mono>backend/zoning_cache_build.py</Mono>) does a <Accent>deterministic full-section fetch</Accent> of
            the complete bulk-standards table per district chapter (no semantic search, no reranker), runs it through
            Haiku, then does a <Accent>hybrid merge</Accent>: the table is authoritative for FAR / height / coverage,
            and the AI adds the setbacks and minimum-lot values the table lacks. The result —{" "}
            <Accent>57/59 zones high-confidence, 0 FAR errors</Accent> — is committed
            to <Mono>ingestion/data/zoning_cache.json</Mono> and read at request time
            by <Mono>zoning_cache.py</Mono>, falling back to the table on a miss.
          </P>
          <P>
            Known limits: AI-supplied setbacks/min-lot are not cross-validated against an authoritative source the way
            the FAR/height/coverage table is, so they carry lower trust; parking ratios were deferred (feeding the
            parking section alongside the bulk table regressed FAR extraction). A deploy gotcha worth recording: a
            committed data artifact needs a <Mono>.dockerignore</Mono> allowlist entry too, not just a{" "}
            <Mono>.gitignore</Mono> exclusion — the first push built without the cache and CI false-reported green.
          </P>

          {/* ── Payments & Monetization ── */}
          <SectionHeading id="payments">Payments &amp; Monetization</SectionHeading>
          <SinceReplaced date="November 14 and 16, 2026">
            One plan replaced both price points: Pro at $19 a month or $199 a year, read from Stripe's own subscription
            state through signed, idempotent webhooks, with a Billing portal for the card, invoices and canceling (decision
            Item 123). The $25 report and the $99 price are retired. Payments stay off until production Stripe keys are set.
            Since November 16, 2026 Pro also opens the Deep analysis on every lot, and the free plan on one lot (decision
            Item 124).
          </SinceReplaced>
          <P>
            Two price points, both through <Accent>Stripe</Accent> (<Mono>backend/payments.py</Mono>): a one-time{" "}
            <Accent>$25 Development Feasibility Report</Accent> and a <Accent>$99/mo Pro</Accent> subscription
            (unlimited reports). The a-la-carte report is the wedge — the decision is "is this worth $25 for this
            parcel right now?", a far lower bar than "$99/mo forever" — and after a few reports the Pro math makes
            itself obvious ("4 reports ≈ a month of Pro").
          </P>
          <Table
            headers={["Endpoint", "Purpose"]}
            rows={[
              ["POST /api/checkout/report", "Stripe Checkout session for a single $25 report"],
              ["POST /api/checkout", "Stripe Checkout session for the $99/mo Pro subscription"],
              ["POST /api/webhook/stripe", "Webhook → records the purchase / activates the subscription"],
              ["GET /api/report/access", "Entitlement check before generating or re-downloading a report"],
            ]}
          />
          <P>
            While Stripe keys are not configured (as on production today), <Mono>GET /api/payments/status</Mono> reports that report
            purchases and Pro subscriptions cannot start, and the buy buttons say "purchases coming soon" instead of failing
            silently — sample reports and access-code redemption, which need no Stripe, keep working, and checkout returns
            automatically once keys are present. Retried Stripe webhooks are idempotent, so a redelivery cannot double-count the
            funnel's money step.
          </P>
          <P>
            Purchases are <Accent>PIN-keyed</Accent>: the <Mono>report_purchases</Mono> table (schema v9) records the
            14-digit pin, so entitlement is checked against the exact parcel. The frontend's report functions
            (<Mono>fetchReport</Mono>, <Mono>createReportCheckoutSession</Mono>, <Mono>checkReportAccess</Mono>) all
            take a whole <Mono>SelectedParcel</Mono> and derive the wire params internally — hand-constructing report
            identity is a compile error. Legacy pin-less purchase rows stay entitled permanently via a 4-decimal
            coordinate match. Stripe's success URL is <Mono>?pin=…&amp;report_purchased=1</Mono>, which the Property Profile
            reads to auto-download the report right after payment.
          </P>

          <Sub>Pro, from Stripe&apos;s own state</Sub>
          <P>
            The November billing work (Item 123) replaced both price points with one plan, Pro at $19 a month or $199 a year, and
            the free plan was written so it is never punished: no blurred or locked walls, the paid depth in one quiet place. The
            code is described under Engineering Challenges (the plan is computed when read, never written into the role; every
            webhook is signed, recorded once and answered by asking Stripe for the current state). It is merged dark:
            purchases switch on only when the secret key, the webhook secret and both price ids are set, and the server refuses to
            start with a live key anywhere but production. Settings&apos; Plan section reads <Mono>/api/subscription</Mono> after a
            checkout and never trusts the <Mono>?checkout=done</Mono> in the address.
          </P>

          {/* ── Deep Analysis ── */}
          <SectionHeading id="deep-analysis">Deep Analysis</SectionHeading>
          <P>
            The sixth tab of the Property Profile answers a builder&apos;s own question: <em>what is the most I can pay for this
            land</em> for a project I choose, sold as units, rented out or, for 2&ndash;6 units, sold as one building. It is the
            report&apos;s numbers worked as a land bid, with no model calls: break-even per unit, taxes once built, cash in, a
            &plusmn;10% stress grid, and three rings (floor area, units, height) that turn red over a limit. Pro opens it on every
            lot; a free account gets one lot of its choosing (Items 124, 133).
          </P>
          <P>
            It was built, then parked by the owner as an open question: a land-bid calculator is arithmetic any spreadsheet can do,
            and the inputs that decide the answer were ours to guess. The default sale price was the area&apos;s median condo of any
            size or age, so the 3-flat starting project bid $49,000 on a Lincoln Park lot. It came back only after the one input
            that mattered was measured: what a new home sells for, per gross square foot, by community area. Build cost stays the
            builder&apos;s own number.
          </P>
          <Table
            headers={["Version", "What \"new\" meant", "Sales", "Areas with their own", "Leave-one-area-out miss"]}
            rows={[
              ["Item 124 (Nov 16)", "Sold within 2 years of the year built", "71", "13", "16% (8 areas)"],
              ["Item 133 (Nov 18)", "A unit's first arm's-length sale, at most 5 years after the year built", "533", "22", "15.4% (15 areas)"],
              ["Whole building, 2–6 units", "A building's first sale within 2 years of being built", "110", "29", "29.7% (11 areas): shown as Low confidence"],
            ]}
          />
          <P>
            Two findings shaped the method. A condo unit&apos;s own size is filled for about 9% of units, so the size basis is the
            building&apos;s area times the unit&apos;s ownership share, which runs 1.08 times the unit on newer buildings: gross area
            with common space, which is what the zoning&apos;s floor area counts. And new sales were too few to price an area
            directly (one in all of 2025, likely the Assessor recording the year built late), so the figure is the area&apos;s condo
            level times a citywide new-build premium, 1.256 in the second version. Most of the city has no new condo sale of its
            own, so for most areas the figure carries a premium measured mostly on the North Side, and the source line says so.
            No government source publishes Chicago new-condo prices per square foot; the nearest, the Census&apos;s new
            single-family price for the Midwest, excludes the lot and only bounds the structure from below. The whole-building price
            misses by about a third when tested the same way, so its slider says &ldquo;can be off by about a third here; use your
            broker&apos;s number&rdquo;.
          </P>
          <P>
            The tab itself went through three owner reviews on localhost. The final shape is one Project panel with a dropdown (the
            two ready-made projects from the lot&apos;s zoning and up to six of the builder&apos;s own; editing a ready-made one saves
            a copy), Your numbers beside it with fixed slider ranges (the first version&apos;s maximum was twice the dragged value, so
            the sliders ran away), and the buildable footprint with its front edge from Chicago&apos;s address grid, which found the
            front for 95 of 95 test outlines where the first method found 51.
          </P>

          {/* ── Property Discovery ── */}
          <SectionHeading id="discovery">Property Discovery</SectionHeading>
          <P>
            Discovery is the second workflow: "find me parcels worth evaluating." It's a filter/search workbench
            covering the <Accent>full city — all 77 community areas / ~949k parcels</Accent> — where each result flows
            straight into the Evaluate pipeline (click a row → Property Profile → Report). Free users see a top-10 teaser;
            premium users get the full list, an interactive map, and CSV export.
          </P>
          <Sub>Compile, don't evaluate</Sub>
          <P>
            The frontend (<Mono>frontend/src/discovery/</Mono>) never filters data itself — it compiles panel/topic/text
            inputs into a <Mono>SearchRequest</Mono> and renders chips and summaries from the server's canonical query
            state (<Mono>response.cqs</Mono>), so the UI can never disagree with what the server actually ran. The
            backend (<Mono>backend/discovery/</Mono>) holds the predicates, evaluator, and registry, and serves three
            routes: <Mono>/search</Mono> (rows), <Mono>/search/pins</Mono> (the full coordinate set for the map), and{" "}
            <Mono>/search/export</Mono> (premium CSV).
          </P>
          <Sub>One query, two windows, one truth</Sub>
          <P>
            The list is the canonical paginated window; the map is a separate full-coordinate window, never a reconstruction
            from the rows currently loaded. Each issued search starts both requests together, and only the latest request may
            commit. Map points are accepted only when their data version, total and expected cardinality agree with the list;
            otherwise the valid list remains visible and the map says it could not be checked. A 5,000-point display cap,
            missing-coordinate count and true result total are reported separately, so "not plotted" never means "not found."
          </P>
          <SinceReplaced date="November 14, 2026">
            Discovery's map is now MapLibre over our own lot tiles, with no Mapbox and no deck.gl: every lot filled by the
            chosen measure, matches outlined, a block grid when zoomed out (decision Items 90–91, 104 and 125). The paragraph
            below describes the map it replaced.
          </SinceReplaced>
          <P>
            The map key is derived from the exact points passed to deck.gl: free users get named Property Use counts and
            view-only dots; Pro users get Redevelopment Upside bins plus hover and click. Row hover or keyboard focus marks the
            same parcel with an orange ring without replacing its data color. A Pro map hover may scroll only a result row that
            is already loaded — it never fetches or mutates the list. Phones expose the counted key through a keyboard-operable
            disclosure kept clear of Mapbox controls; desktop keeps it visible. Theme changes swap the Mapbox style while
            preserving camera state and rebuilding the deck.gl layers after <Mono>style.load</Mono>.
          </P>
          <Sub>The prospecting index</Sub>
          <P>
            Filtering ~949k parcels interactively requires a precomputed index with derived fields:{" "}
            <Mono>value_percentile</Mono>, an <Mono>upside_score</Mono> heuristic (documented v1, not oversold),{" "}
            <Mono>is_teardown_candidate</Mono>, and transit proximity, plus a <Mono>populated_fields</Mono> manifest
            that drives honest cold-start behavior. Recipe shortcuts ("undervalued multifamily") show 3-state counts —
            "Live · N" / "No matches yet" / "Needs data" — instead of advertising filters that can't run. Building the
            index surfaced the <Accent>CCAO valueless-latest-year bug</Accent>: the assessor's in-progress year has
            null value columns that Socrata omits from JSON, so a naive "latest year" join resolved every parcel to a
            valueless row — fixed by requiring a non-null total (and verified safe in the scorecard/report path too).
          </P>
          <Sub>Memory-bounded, off-box build</Sub>
          <P>
            The full-city index is built off the live backend (<Mono>docker compose run --rm</Mono>, its own cgroup,
            shared data volume) and is memory-bounded by construction: per-community-area ingest plus a streaming
            finalize that recomputes percentiles/manifests over the SQLite index in chunks. Full 77-CA runtime is
            ~2.98 GB RSS — 39% of the 8 GB box, ~2.37 KB/parcel. (The earlier "1.8M parcels won't fit" worry was a unit
            error: that figure is Cook County <em>with</em> suburbs; Chicago's 77 CAs are ~949k.) A monthly refresh
            timer keeps it current. The October census of built-vs-allowed (Room to Build, above) found 66,692 of those rows
            sat outside the city, tagged to a nearby area; they were pruned, and the production index holds 882,328.
          </P>

          <Sub>Making a search fast</Sub>
          <P>
            In late October every search ran the evaluator over every parcel in Python, sorted the survivors with a comparison
            function, then scanned the index again once per filter for its diagnostics, and the page made two such calls per edit.
            A profile showed the comparator was 85&ndash;95% of a broad query. Two stable key sorts replaced it, proven identical
            to the old comparator on randomized data that keeps the old code as the test&apos;s oracle; the missing-value counts
            moved inside the single filter pass; and results are cached by the data version, the snapshot and the canonical query,
            so a tag on the request can never split or merge entries. An unfiltered search went from 8.1 s (both calls) to about
            0.5 s, and a repeat or an undo answers in 1&ndash;11 ms. The cache&apos;s memory budget was measured, not assumed: each
            citywide result costs 17&ndash;20 MB, so the budget was cut to 4 million PINs, about 130 MB at worst on a box whose index
            alone is 3 GB (Discovery redesign, Phase 1). The same arc turned edits into drafts that run only on &ldquo;Update
            results&rdquo;, and asked for the list and the map&apos;s points in one request.
          </P>

          <Sub>Land that is not a building site</Sub>
          <P>
            The owner noticed the new map drew roads but no rail, and that lots under the elevated L read as room to build. Three
            sources each knew part of it: the CTA&apos;s line drawings (which the City calls approximate), the federal rail network
            (updated October 2026), and the regional planning agency&apos;s 2023 land-use codes for rail right-of-way. A blind check
            by the owner in Street View decided between them: the land-use code was right 33 of 34 times, the CTA line alone 3 of 8,
            the federal line alone 2 of 5. So <Accent>a line drawn on a map never marks a lot by itself</Accent>; the land-use code
            or the Assessor&apos;s railroad class does (Item 128).
          </P>
          <P>
            The owner&apos;s next look found rail drawn through lots still marked buildable (a rail yard in Fuller Park, station
            lots on Fullerton), and asked for a systematic way to find the rest. A read-only audit measured every lot against the
            base map&apos;s own parks and water, the land-use codes and every drawn rail line:
          </P>
          <Table
            headers={["Lots", "Before", "After"]}
            rows={[
              ["Drawn \"not known\"", "37,606", "25,763"],
              ["… at least half inside a Park District park", "3,419", "1"],
              ["… at least half under the City's water", "410", "0"],
              ["Park lots showing room to build", "36", "0"],
              ["Cemetery lots showing room to build", "4", "0"],
            ]}
          />
          <P>
            Rail, water, parks, cemeteries and road land are now hidden by default with a visible count, never given room to
            build, and named on the Profile (&ldquo;Rail right-of-way: not a building site&rdquo;). Parks and water are not drawn
            as lots at all, so the river reads as water. A tax-exempt school or church whose room can&apos;t be computed is named
            &ldquo;Exempt institution&rdquo; instead of a dotted blank. The 25,763 still unknown are a different gap, homes and
            shops with no building area on record, left for its own measured fill.
          </P>

          <Sub>Suggest a correction</Sub>
          <P>
            About 80,000 lots carry an estimated floor area (the City&apos;s 2015 footprint times its recorded stories), and checked
            against the Assessor&apos;s condo areas the estimate runs a median 22% low. The owner wanted the Wikipedia idea: anyone
            who sees a wrong figure says so, a person reviews it, and accepted ones are applied (Item 129). The form is one pencil
            icon beside the lot card&apos;s close button, opening a dialog on a laptop and a full-screen sheet on a phone: what is
            wrong as chips (stories, floor area, no building now, a condo or not, other), a story count typed rather than stepped
            (twenty stories is two keys), &ldquo;too high&rdquo; or &ldquo;too low&rdquo; for floor area since nobody outside knows
            a building&apos;s square feet, and an optional note.
          </P>
          <P>
            Signed-out visitors can report too, tracked by the signed cookie the question allowance already sets and a keyed hash
            of their network (never the raw IP, cleared at review), with tighter limits and a lower place in the queue. Nothing is
            ever applied on a report&apos;s word, even when several agree: an admin queue shows what the card showed, what the
            reporter says and their past record, and an accept writes to a committed file that the next index build applies. The
            precedence rule is the safeguard: <Accent>a reviewed report replaces only our own estimate</Accent>; any Assessor,
            commercial or public-land record always wins, and a report that contradicts one is kept as a case to send to the
            Assessor. A corrected lot shows a small reviewed-report icon beside its figure. Once 50 story corrections are accepted,
            they become labeled data for recalibrating the estimate itself.
          </P>

          {/* ── 9. Conversation Management ── */}
          <SectionHeading id="conversation">Conversation Management</SectionHeading>

          <Sub>Multi-Turn Context Synthesis</Sub>
          <P>
            When a user sends a short follow-up or answers a clarification question, the raw message often lacks
            enough context for the router. A pre-routing step uses Claude Haiku (300-token budget) to synthesize
            the conversation history into a self-contained query.
          </P>
          <P>
            Example: User asks "What's the zoning?" → Assistant asks "Which address?" → User says "Wicker Park" →
            Haiku synthesizes "What's the zoning in Wicker Park?" before routing.
          </P>
          <P>
            Detection heuristics in <Mono>needs_synthesis()</Mono>: very short messages ({"<"}50 chars) after an
            assistant question; context references ("their", "it", "what about"); follow-up patterns
            ("do you have", "how do I"); short questions lacking explicit location keywords. A deterministic
            regex-based check detects neighborhood switching ("compare to Englewood", "what about Lincoln Park")
            before falling back to LLM synthesis.
          </P>

          <Sub>Per-Message Context Snapshots</Sub>
          <P>
            Each assistant message stores its own <Mono>context</Mono>, <Mono>plan</Mono>, <Mono>mapData</Mono>,
            and <Mono>mapFetchedAt</Mono>. Citations remain valid across multi-turn conversations —
            you can't accidentally cite context that was computed for a different query. Clicking a past user
            message loads that question's sidebar state.
          </P>

          <Sub>Question allowances</Sub>
          <P>
            One counter per visitor in SQLite (<Mono>backend/quotas.py</Mono>), so a deploy can't reset it: three
            questions in total for a signed-out visitor (a signed cookie, plus a soft daily ceiling per network so
            clearing cookies doesn't mint more), 50 a month on a free account and 200 on Pro, counted in Chicago
            calendar months. A question is taken with one atomic upsert ("add one only while under the limit"), so fifty
            requests at once against a limit of fifty admit exactly fifty, and it is given back when the turn ends
            without an answer. A daily and a monthly spend cap sum every model call. The old cap of 10 questions per
            conversation is gone; history sent to the model is already bounded.
          </P>
          <P>
            Ten days after launch the owner watched a signed-out visitor get &ldquo;1 question left&rdquo; and keep asking. The
            production database showed seven turns in three minutes: two answered, five off-topic questions about the mayor that
            the router met with a clarifying question. A clarification gave its question back, which was right for a real
            &ldquo;which address?&rdquo;, but the router also uses clarification for off-topic questions, so the free ones never
            ran out, and each still cost one or two model calls. The cap itself had held (no signed-out counter has ever passed 3).
            Now a clarification is free only while a small allowance lasts (three, on the same period as the questions), and it
            never gives back the network&apos;s daily count, so clearing cookies can&apos;t mint free clarifications either. Three
            of the new tests fail on the old code (Item 135).
          </P>

          <Sub>Conversation Sharing</Sub>
          <P>
            Users can share conversations via a unique URL-safe token. <Mono>POST /api/conversations/:id/share</Mono> generates
            the token (one per conversation). The shared view at <Mono>/s/:shareToken</Mono> is fully read-only — same
            chat UI, sidebar, and map, but no input box and no modification. Shares are revokable
            via <Mono>DELETE /api/conversations/:id/share</Mono>. The share token has a <Mono>CASCADE</Mono> foreign
            key — deleting the conversation automatically revokes the share.
          </P>

          <Sub>SQLite Persistence</Sub>
          <P>
            WAL mode via <Mono>aiosqlite</Mono>, singleton connection, schema v23 (migrated in place on start-up). Tables: <Mono>conversations</Mono>,
            <Mono>messages</Mono> (with JSON blob columns for context/plan/mapData), <Mono>uploads</Mono>,
            <Mono>llm_calls</Mono>, <Mono>request_logs</Mono>, <Mono>schema_version</Mono>,
            <Mono>users</Mono>, <Mono>refresh_tokens</Mono>, <Mono>share_tokens</Mono>, <Mono>report_purchases</Mono> (v9),
            and <Mono>events</Mono> (v10, usage analytics); v11 made purchases PIN-bound, v12 added account-deletion
            tombstones, v13 newsletter subscribers, and v14 early-adopter access codes with a time-boxed premium grant. Since then:
            v15 the facts an answer rested on and each report render, v16 the daily &ldquo;since then&rdquo; cache, v17 saved lots and
            searches, v18 the question counters, v19 sign-in identities apart from users, v20 subscriptions and the Stripe events
            already applied, v21 Deep analysis projects, v22 and v23 lot corrections and what a review applied. JSON blob columns
            because context/plan/mapData are written once and read whole — no query benefit from normalization
            for a single-user app.
          </P>

          {/* ── 10. Authentication & Security ── */}
          <SectionHeading id="auth">Authentication & Security</SectionHeading>

          <Sub>Google OAuth2 Flow</Sub>
          <SinceReplaced date="November 13, 2026">
            Sign-in is now Google, Apple or Microsoft through OpenID Connect, with state, a nonce, PKCE where the provider allows
            it and the ID token checked against the provider&apos;s keys. An account is reached only by a provider&apos;s own id for
            the person, never by email; a second method is added deliberately from Settings (decision Item 121, and the
            Engineering Challenges entry on email linking). The tiers below became plans: question allowances per visitor and per
            month (Item 120, under Conversation Management) and Pro from Stripe (Item 123).
          </SinceReplaced>
          <P>
            One-click sign-in via Google OAuth2 redirect. The backend handles the full authorization code flow:
            <Mono>/api/auth/google</Mono> redirects to Google's consent screen, <Mono>/api/auth/google/callback</Mono> exchanges
            the authorization code for user info, creates or updates the user in SQLite, issues JWT tokens,
            and redirects back to the frontend with cookies set.
          </P>

          <Sub>Token Architecture</Sub>
          <Table
            headers={["Token", "TTL", "Storage", "Purpose"]}
            rows={[
              ["Access Token", "15 minutes", "httpOnly cookie", "Authenticates API requests"],
              ["Refresh Token", "7 days", "httpOnly cookie (path=/api/auth)", "Rotates access tokens silently"],
              ["CSRF Token", "15 minutes", "JS-readable cookie", "Double-submit pattern for state-changing requests"],
            ]}
          />
          <P>
            Refresh tokens use hash-based rotation: the database stores <Mono>sha256(token)</Mono>, not the raw token.
            On refresh, the old token is invalidated and a new one is issued. CSRF protection via double-submit
            pattern — the frontend reads the CSRF cookie and sends it as a header on every non-GET request. All
            cookies set <Mono>Secure</Mono> and <Mono>SameSite=Lax</Mono> in production.
          </P>

          <Sub>User Tiers</Sub>
          <Table
            headers={["Tier", "Access", "How Assigned"]}
            rows={[
              ["anonymous", "3 queries/day, basic features", "No sign-in"],
              ["free", "25 queries/day, conversation history", "Google sign-in"],
              ["premium", "100 queries/day, all features", "Manual upgrade or an early-adopter access code"],
              ["admin", "Unlimited, admin dashboard", "Database flag"],
            ]}
          />

          <Sub>Frontend Auth Integration</Sub>
          <P>
            <Mono>AuthProvider</Mono> wraps the app, exposing <Mono>useAuth()</Mono> throughout. There is{" "}
            <em>no</em> gate on <Mono>sendMessage</Mono> — anonymous chat works at the server-enforced 3/day IP limit
            (in-memory only, never persisted), so the front door doesn't ask for an account. The sign-in modal appears
            only at identity moments (save/share, purchase, or a 429 rate-limit). The <Mono>401-interceptor</Mono>{" "}
            in <Mono>authFetch()</Mono> intercepts expired tokens:
            attempts <Mono>POST /api/auth/refresh</Mono> (coalescing concurrent refreshes via a module-level
            promise), re-reads the CSRF cookie, and retries the original request once. Dev mode
            (<Mono>GOOGLE_CLIENT_ID</Mono> unset) bypasses auth entirely — no sign-in UI shown.
          </P>

          {/* ── 11. Rate Limiting ── */}
          <SectionHeading id="rate-limiting">Rate Limiting</SectionHeading>
          <SinceReplaced date="November 12, 2026">
            Chat questions are no longer limited in memory: one durable counter per visitor in SQLite, so a deploy can&apos;t reset
            it, with 3 questions in total signed out, 50 a month on a free account and 200 on Pro, and daily and monthly spend caps
            that see every model call (decision Items 120 and 135). The in-memory window below stays only as an hourly burst
            guard, where a reset on deploy is harmless; the daily limits in its table are history.
          </SinceReplaced>
          <P>
            In-memory sliding-window rate limiter with per-user and per-tier limits. No Redis dependency — the
            single-process architecture means in-memory state is correct and simpler. Rate limit state resets
            on server restart, which is acceptable for this scale.
          </P>
          <Table
            headers={["Tier", "Per Hour", "Per Day"]}
            rows={[
              ["Anonymous", "3", "3"],
              ["Free", "10", "25"],
              ["Premium", "30", "100"],
              ["Admin", "Unlimited", "Unlimited"],
            ]}
          />
          <P>
            A <Accent>daily API budget cap</Accent> ($5/day default, configurable) guards against runaway LLM costs
            regardless of tier. When the cap is hit, all non-admin users get a 429 with a <Mono>Retry-After</Mono> header
            indicating seconds until the budget resets. The budget is computed from <Mono>llm_calls</Mono> table cost
            estimates (Sonnet $3/$15 per MTok, Haiku 4.5 $1/$5 per MTok, prompt-cache reads at 0.1× input and five-minute cache writes at 1.25×).
          </P>

          {/* ── Security & Hardening ── */}
          <SectionHeading id="security-hardening">Security &amp; Hardening</SectionHeading>
          <P>
            In September 2026 the repository was reviewed the way an outside engineer would read it — code, then the live site,
            then the server — before it was shared. The result was a day of fixes (PRs #24–#30) and a one-time server hardening
            run. The common thread: most of the dangerous defaults were <em>convenient for development and wrong for
            production</em>, and nothing in a green test run would have said so.
          </P>

          <Sub>The rate limit the client could rewrite</Sub>
          <P>
            Anonymous chat limits were keyed on the leftmost <Mono>X-Forwarded-For</Mono> entry — a header the client controls.
            Sending a different value on each request meant unlimited anonymous chat and, with it, a way to exhaust the{" "}
            <em>global</em> daily LLM budget for every user. The trust chain is now explicit: nginx trusts{" "}
            <Mono>CF-Connecting-IP</Mono> only from Cloudflare's published ranges, overwrites <Mono>X-Real-IP</Mono> and{" "}
            <Mono>X-Forwarded-For</Mono> with the real peer instead of appending to what the client sent, and the application
            reads only <Mono>X-Real-IP</Mono>, and only from a private-network peer. IPv6 clients are bucketed per /64 so rotating
            within an allocation doesn't reset the window. Verified against a header-echo backend: forged headers from a
            non-Cloudflare source never reach it.
          </P>

          <Sub>Ids were enough</Sub>
          <P>
            Several endpoints treated knowing an id as authorization. Upload download and delete had no auth at all; the
            conversation-uploads list accepted anonymous callers; the share-token endpoint returned any conversation's token to
            any signed-in user; <Mono>/chat</Mono> loaded turn summaries for whatever conversation id it was handed and attached any
            upload ids to the model prompt, pulling another user's questions and files into the caller's request; and "clear all
            conversations" deleted the entire uploads directory — every user's files. Every path now checks ownership, unauthorized
            ids return 404 so they cannot be probed, and conversation ids are random UUIDs instead of a timestamp plus{" "}
            <Mono>Math.random</Mono>.
          </P>

          <Sub>A production that didn't know it was production</Sub>
          <P>
            Three settings had development defaults that are vulnerabilities in production: no <Mono>GOOGLE_CLIENT_ID</Mono>{" "}
            disables auth (every request becomes an admin), no <Mono>JWT_SECRET</Mono> falls back to a key published in the
            repository, and no <Mono>STRIPE_WEBHOOK_SECRET</Mono> skips signature checks, so a forged event could grant premium.
            With <Mono>ENVIRONMENT=production</Mono> the app now <Accent>refuses to start</Accent> if any of these is missing or
            weak, or if secure cookies are off or the frontend URL isn't https; unsigned webhooks are rejected in production
            regardless. Related: <Mono>/api/report?mock=true</Mono> replaced every section with fixture data for template QA, and
            any user with access to a parcel's report could request it — a PDF of invented numbers presented as that parcel's
            feasibility report. It is now admin-only.
          </P>

          <Sub>Input that reaches something expensive</Sub>
          <P>
            A ~2,000-character address returned a bare 500 (the geocoder's firewall answers with a 200 and an HTML page, and only
            timeouts and status errors were caught); the <Mono>pin</Mono> parameter was interpolated unchecked into a SoQL filter;
            chat history had no length cap, so one request could carry an arbitrarily large forged history into a paid model call;
            and the <Mono>language</Mono> code was interpolated verbatim into the system prompt. Addresses are capped, PINs are
            normalized to digits and length-checked, history is capped per message and in total, and language is normalized to a
            supported code.
          </P>

          <Sub>The CSP that blocked its own scripts</Sub>
          <P>
            The inline pre-paint theme script was blocked on every page (the policy carried no hash), and the session-replay
            analytics hosts were missing, so replay recorded nothing — the content-security policy was quietly breaking the
            site's own features. The policy is now defined once and referenced from both server blocks, with the script's
            hash, <Mono>object-src</Mono>, <Mono>base-uri</Mono> and <Mono>form-action</Mono> added. Default servers drop requests
            for unknown hosts and reject TLS handshakes without the site's SNI, so scans of the bare origin address get nothing.
          </P>

          <Sub>Deploying as root</Sub>
          <P>
            The deploy job logged in as <Mono>root</Mono> with a key that could do anything on the box and did not verify the
            server's host key. Deploys now run as a dedicated <Mono>deploy</Mono> user whose key can run exactly one forced
            command — fast-forward only, fails on a broken build — with the host-key fingerprint pinned, inside a protected{" "}
            <Mono>production</Mono> environment limited to <Mono>main</Mono>. The server side of this was a written, executed
            runbook: an admin user created before root login was disabled, password authentication off, an origin firewall that
            admits web traffic only from Cloudflare, unattended security upgrades, and a nightly database backup. Running it for
            real produced two corrections worth keeping: a <Mono>--system</Mono> user otherwise gets <Mono>/nonexistent</Mono> as
            its home directory, so sshd never finds its key; and the deploy action's SSH client negotiates{" "}
            <em>ECDSA</em> first, so pinning the ed25519 fingerprint fails with "host key mismatch". The runbook also caught a
            wrong claim of our own — the backup script's default path was wrong, so the repository assumed no backups existed, but the
            server's cron entry had passed the right path all along; both the script and the docs were corrected.
          </P>

          <Sub>The vector database that was open to the internet</Sub>
          <P>
            While planning a corpus update, <Mono>docker-compose.yml</Mono> turned out to publish the vector store's port on{" "}
            <Mono>0.0.0.0</Mono>, and Qdrant ships with no authentication: the production index was readable <em>and writable</em>{" "}
            from the public internet with a single <Mono>curl</Mono>. The obvious fix is wrong: adding a loopback mapping in the
            production override would have <em>appended</em> to the list under Compose's merge semantics, leaving the public binding
            alive while looking closed. The fix removes host publishing from the base file (the backend reaches the store over the
            compose network) and republishes on <Mono>127.0.0.1</Mono> only in the development override that production never
            loads. After the change the production collection was checked point-for-point against the local corpus.
          </P>

          <Sub>A code reviewer that never ran</Sub>
          <P>
            The project's AI pull-request review workflow had failed at environment validation on every PR for three months — its
            API key was never configured — leaving a permanently red check that reviewed nothing. It was replaced with what is free
            on a public repository: CodeQL (<Mono>security-extended</Mono>, deliberately not the noisier quality pack), secret
            scanning with push protection, Dependabot alerts and security updates, and grouped monthly version updates. The scope
            change is stated plainly: <em>CodeQL finds security issues, not correctness bugs, so there is currently no general
            automated reviewer.</em>
          </P>
          <P>
            The first CodeQL run produced the most consequential finding: the SSH deploy action was referenced by a{" "}
            <em>mutable tag</em> on the very step that receives the production SSH key. It is now pinned to a commit SHA, and every
            job declares least-privilege permissions. Twenty-three log-injection alerts (user-controlled strings reaching logs)
            were fixed once, centrally, with a filter on the root log <em>handlers</em> that escapes CR/LF — handlers rather than
            loggers because a handler sees library loggers too, and rather than editing 23 call sites because the 24th would
            escape. CodeQL cannot see a runtime filter, so those alerts are dismissed with a written reason; the policy is to keep
            the Security tab at zero open so a real finding stays visible.
          </P>

          <Sub>Dependency triage, and what a green check proves</Sub>
          <P>
            Twelve Dependabot PRs arrived at once. Nine safe ones were batched into a single change, because every merge to{" "}
            <Mono>main</Mono> is a deploy — ten merges would have meant ten container rebuilds and ten brief outage windows —
            taking npm vulnerabilities from 14 to 2. Two were rejected despite passing CI: a Python 3.11→3.14 runtime bump passed
            because the test job installs Python separately and never builds the Dockerfile, and a test-tooling major passed because
            npm only <em>warns</em> on a Node engine mismatch. A green check is evidence of what CI ran, not that a change is safe.
          </P>

          {/* ── 12. Map & Geo ── */}
          <SectionHeading id="map">Map & Geo Visualization</SectionHeading>
          <SinceReplaced date="November 14, 2026">
            Mapbox GL JS and deck.gl were replaced by MapLibre GL over our own vector tiles (base, zoning, lots, buildings),
            drawn in a city-builder style with no satellite imagery by default and no map token; both libraries were deleted
            with the old UI (decision Items 80, 90–91 and 125). The sections below describe the maps they drew; The One Map,
            after them, describes today&apos;s.
          </SinceReplaced>

          <Sub>Mapbox + deck.gl Over Leaflet</Sub>
          <P>
            WebGL rendering handles thousands of points smoothly in the sidebar's constrained viewport. deck.gl's
            declarative layer API makes filter toggling trivial — just rebuild the layers array. Leaflet with
            SVG overlays would struggle at 2,500 crime points. The chat map follows the app theme (the dark basemap{" "}
            <Mono>dark-v11</Mono> in dark mode); the Property Profile's place map adds a satellite ⇄ streets toggle.
          </P>

          <Sub>Layer Stack</Sub>
          <P>
            Layers render bottom-to-top, but a thematic map is not one undifferentiated WebGL sheet. The Property
            Profile inserts zoning fill below the basemap's road lines, then draws district outlines and labels above
            the streets, with the orange subject parcel highest. Broad boundary polygons paint before narrow ones.
            The chat map keeps polygon layers below point layers so crime, 311 and permit dots remain clickable.
          </P>
          <Table
            headers={["Layer", "Type", "Details"]}
            rows={[
              ["Zoning Districts", "GeoJsonLayer + TextLayer", "Coverage-safe exact classes, intensity steps, backend interior anchors"],
              ["Overlay Districts", "GeoJsonLayer", "Fixed semantic colors for landmark, historic, TOD, ADU, SSA and lakefront boundaries"],
              ["Incentive Zones", "GeoJsonLayer", "Restrained fixed TIF, Enterprise Zone and other incentive families"],
              ["Parcel Boundary", "GeoJsonLayer / IconLayer", "Highest layer; approximate identity is half-alpha with a dashed outline"],
              ["Discovery Parcels", "ScatterplotLayer", "Up to 5,000 query-consistent points; counted Property Use or Upside key"],
              ["Crime", "ScatterplotLayer", "30 named types with semantic colors (hot reds=violent, cool blues=non-violent)"],
              ["311", "ScatterplotLayer", "14 departments with distinct colors, hash-based fallback"],
              ["Permits", "ScatterplotLayer", "8 normalized types, radius scaled by estimated_cost"],
              ["Transit Stations", "ScatterplotLayer", "Nearby CTA/Metra stations with line colors"],
              ["Address Pin", "ScatterplotLayer", "Blue dot with white stroke at queried address"],
            ]}
          />

          <Sub>A zoning quilt is a coverage</Sub>
          <P>
            The first parcel map simplified every zoning polygon independently by roughly ten metres. Adjacent districts
            chose different replacement edges, exposing false triangular gaps around Milwaukee, North and Damen. The map
            service now clips the requested envelope and simplifies the polygons as one Shapely coverage at about one metre.
            It accepts the result only when geometry, feature properties and the union are preserved; otherwise it sends the
            clipped raw City geometry. Labels are also geometry facts: the backend emits one interior visual centre per exact
            district class instead of asking the browser to average ring vertices. The recorded regression fixture came from
            Chicago Zoning MapServer layer 1 on October 25, 2026.
          </P>

          <Sub>Dynamic Filters</Sub>
          <P>
            Filter controls adapt based on what the router requested. Crime-only query → crime-type sub-filters
            with 1% threshold (types below 1% bucketed into "Other"). 311-only → department filters. Overview →
            source-level toggles. All filters compose: type toggles → arrest/status/cost filter → date range slider.
          </P>
          <P>
            Solo toggle behavior: single-click isolates a type, double-click resets to all.
            Click-to-detail popup shows all fields for that item, with coordinates as a Google Maps Street View link
            (<Mono>map_action=pano</Mono>).
          </P>

          <Sub>Zoning Overlay</Sub>
          <P>
            The color key starts with Chicago's familiar zoning families, then the numeric dash suffix produces a bounded
            intensity step inside that family: B1-1, B2-2 and B3-3 no longer collapse into one swatch. Planned developments
            and suffix-free classes use stable fallbacks. The Profile puts the fill below road geometry while keeping exact
            labels, outlines and the subject parcel above it; the shared chat map keeps compatible colors and tooltips.
          </P>

          <Sub>Map Legends</Sub>
          <P>
            Property Profile legends are also control surfaces. Each logical source has keyboard-operable On, Dim and Off
            radio choices; Dim stays pickable at 30% opacity, while Off removes fills, outlines, labels and hover targets.
            Rows report exact displayed feature or district counts, plus a separate count for server-withheld geometry.
            Low-confidence polygons use half-alpha fills and dashed outlines; withheld polygons are never rendered or picked.
            Empty and unavailable are different answers. Desktop keeps this in a top-right card; phones use a Layers popover
            that wraps long boundary names without horizontal overflow and stops above Mapbox's bottom-left attribution.
            Discovery uses the same physical clearance rule for its compact counted key, but not the same controls: its key
            describes query results rather than toggling government polygon sources. Both keys derive counts from the same
            filtered render model that supplies deck.gl, so a displayed count cannot drift from the marks on the map.
          </P>

          {/* ── The One Map ── */}
          <SectionHeading id="one-map">The One Map</SectionHeading>
          <P>
            Every map on the site is now one component, <Mono>NextMap</Mono>, on MapLibre GL over tiles we cut ourselves from
            government data, in the look the owner required for the rewrite: the quiet map of the Cities: Skylines city-builder,
            with dim land, meaningful fills, streets as clean gaps and names only when zoomed in (Items 80, 90&ndash;91). How the
            tiles were made and checked is under Engineering Challenges; this is what the map does.
          </P>
          <Table
            headers={["Tile set", "From", "Notes"]}
            rows={[
              ["Base", "The City's street centerlines, parks, water and boundary; the CTA, Metra and federal rail lines", "Streets at their real width in meters; glyphs committed to the repo, so no font server"],
              ["Zoning", "The City's 15,043 districts, asked in the datum they're stored in", "Never simplified; a texture on the two gray families (planned development, transportation) so color is never the only cue"],
              ["Lots", "Discovery's 604,220 outlines, the County's full-precision outline where it still matches", "Carry only shape, PIN and display bands; which lots a search matched is set per PIN in the browser"],
              ["Buildings", "The County's 2022 LiDAR footprints, 779,930 in the city", "Height in feet for 3D; tinted by the zoning under each building"],
              ["Block grid", "Discovery's index", "Below zoom 14, a grid of blocks so the city-wide view stays light"],
            ]}
          />
          <P>
            The map is mounted once per page and never remounted. A tab hands it a view (the camera and which groups are on), so the
            Overview opens close in on the lot and Build opens wider with zoning on; a theme switch repaints every layer in place,
            so sources, feature state and the camera survive it. The lot is black with a white edge (white in dark mode) and gets
            its own house pin when zoomed out; sales, transit and construction permits are canvas-drawn pins above everything; the
            key builds itself from what is on screen, with &ldquo;2 of 3 in view · Show&rdquo; for points off the edge; Street View
            is a link out to Google that stands on the lot&apos;s own address street and faces it, because a click in a Chicago
            lot&apos;s middle is usually nearer the alley (Items 94&ndash;98, 108). Tile URLs carry their file&apos;s version, so a
            rebuilt tile set reaches browsers at once instead of after a day&apos;s cache (Item 117).
          </P>
          <P>
            <Accent>3D.</Accent> A 2D/3D button on every map (Build opens in 3D; on a phone only the expanded map) raises the
            buildings from measured LiDAR heights rather than recorded stories, which covered only 52% of buildings and were off by
            a median 31 ft above six stories. The lot&apos;s own building turns the lot&apos;s color, and on Build an illustrative
            zoning mass rises from the lot: the district&apos;s floor-area ratio times the lot area, spread evenly at 12 ft a floor
            and cut at the height limit, labelled with what it includes and what it does not check (setbacks, coverage, parking,
            bonuses), and never called the largest building allowed. A 6-second rotation held 60 fps on a phone-sized viewport with
            the CPU slowed four times, though on a laptop&apos;s GPU; a real phone is still unmeasured (Item 106).
          </P>
          <P>
            <Accent>Rail and transit.</Accent> Each L line is drawn in the CTA&apos;s own color and each Metra line in Metra&apos;s,
            side by side where they share track (the Loop, the north trunk), with the subway included; freight and Amtrak are a
            thin gray line with cross-ticks; stations are icons with names from zoom 15. The City draws the L
            &ldquo;approximately&rdquo;, so where its line runs within 45 ft of the rail right-of-way but outside it, it is moved
            12 ft inside and smoothed, which cut the built homes the line seemed to cross from 21 to 5 (Item 128).
          </P>
          <P>
            <Accent>Satellite, opt-in.</Accent> The rewrite began with no satellite view anywhere, because imagery competes with
            the lot and the data (Item 78). After living with the map, the owner reversed that for an opt-in only: a Layers button
            with Standard or Satellite, where Satellite is Cook County&apos;s own 2025 six-inch photos drawn under the lot outlines,
            streets and labels. The default style still has no raster source, and a test pins it.
          </P>

          {/* ── 13. Sidebar & Data Cards ── */}
          <SectionHeading id="sidebar-cards">Sidebar & Data Cards</SectionHeading>

          <Sub>Sidebar Layout</Sub>
          <P>
            The sidebar is drag-to-resize (snap-close at {"<"}200px, max 60% of viewport). Collapsed state shows
            a 44px rail with tab icons. Two tabs: <Accent>Data</Accent> (map + analytics + domain cards)
            and <Accent>Sources</Accent> (ranked municipal code chunks with citations). The sidebar auto-opens
            when the first <Mono>context</Mono> SSE event arrives.
          </P>

          <Sub>Domain Cards</Sub>
          <P>
            Eight specialized sidebar cards render structured data from domain orchestrators. Each
            uses <Mono>CollapsibleCard</Mono> — a shared component with expand/collapse animation, header
            with icon, and structured content layout.
          </P>
          <Table
            headers={["Card", "Data Shown"]}
            rows={[
              ["PropertyCard", "Parcel info, characteristics (sq ft, stories, class), assessment history table, sales history"],
              ["RegulatoryCard", "Active overlays with ordinance numbers, flood zone, brownfield proximity, ARO projects"],
              ["IncentivesCard", "TIF district + fund analysis, EZ/OZ status, grant programs (SBIF/NOF), tax incentive class"],
              ["NeighborhoodCard", "Demographics (income, poverty, education), transit access, Walk Score badges"],
              ["ViolationsCard", "Open vs closed counts, category breakdown, recent violations with codes"],
              ["BusinessCard", "License types, top business activities, license count by category"],
              ["FoodInspectionCard", "Pass/fail rates, risk level distribution, recent inspections"],
              ["VacantBuildingsCard", "By-department counts, recent reports with fines"],
            ]}
          />

          <Sub>InfoTooltips</Sub>
          <P>
            Domain-specific terms (overlay names, zone classes, incentive programs, flood zone designations) are
            wrapped in <Mono>InfoTooltip</Mono> components that show hover/tap popovers with plain-language
            definitions. Definitions are centralized in <Mono>termDefinitions.ts</Mono> and
            rendered via a portal-based popover with dotted underline trigger, 150ms hover persistence,
            and click-away dismiss on mobile. Example: hovering "Lakefront Protection District" shows its purpose
            and restrictions.
          </P>

          {/* ── 14. Analytics ── */}
          <SectionHeading id="analytics">Analytics</SectionHeading>

          <Sub>Server-Side MoM Trends</Sub>
          <P>
            Month-over-month trend computation runs server-side in <Mono>analytics.py</Mono>, not just in the
            frontend. The server has access to the complete month of data without sampling bias. Results are
            attached to <Mono>context.analytics</Mono> so Claude can cite specific trends in synthesis.
            Formatted as text (not JSON) — saves ~40% tokens. Skips the current partial calendar month.
            Capped at 8 categories per source, sorted by current count.
          </P>

          <Sub>Custom SVG Donut Chart</Sub>
          <P>
            Built from scratch using SVG arc path geometry. No chart library — avoids adding recharts (~200KB)
            or chart.js (~170KB) for a single chart type. The entire analytics feature adds ~5KB gzipped.
          </P>
          <P>
            Key feature: <Accent>thin-slice ring</Accent>. Slices at or below 2% are nearly invisible in the main
            donut. On hover, a second concentric ring fades in (250ms) outside the main donut, redistributing
            only the thin slices proportionally to fill 360°. A 100ms grace period prevents flicker when the cursor
            crosses the 3px gap. Enlarged invisible hit areas (5px beyond visible arc) improve discoverability.
          </P>

          <Sub>Trend Tables</Sub>
          <P>
            Sortable MoM trend rows with colored directional arrows. Red ↑ for crime increases (increases are bad),
            green ↓ for decreases. Sortable by type, current count, prior count, or trend percentage.
          </P>

          {/* ── Usage Analytics ── */}
          <SectionHeading id="usage-analytics">Usage Analytics</SectionHeading>
          <P>
            Distinct from the LLM-cost observability above, a lightweight first-party tracker
            (<Mono>frontend/src/lib/tracking.ts</Mono>) instruments the funnel so customer validation is backed by
            behavior, not just opinion. No third-party analytics SDK — events are written to the
            app's own <Mono>events</Mono> table (schema v10) and surfaced in the admin engagement dashboard.
          </P>
          <P>
            Sixteen client events trace the path from landing to purchase — among them <Mono>visit_start</Mono> (with
            referrer, UTM parameters and a persisted first-touch attribution), <Mono>hero_address_submit</Mono>,{" "}
            <Mono>scorecard_view</Mono>, <Mono>investigate_click</Mono>, <Mono>chat_message_sent</Mono>,{" "}
            <Mono>report_cta_click</Mono>, <Mono>sample_report_click</Mono>, <Mono>checkout_started</Mono> and{" "}
            <Mono>discovery_search</Mono> — plus two money events, <Mono>purchase_completed</Mono> and{" "}
            <Mono>subscription_started</Mono>, that are written <em>only by the Stripe webhook</em> and excluded from the client
            allowlist, so the funnel's money step cannot be spoofed from a browser. Each carries a per-tab <Accent>session ID</Accent> and a cross-session <Accent>visitor ID</Accent>, so the
            same person can be followed across visits without accounts.
          </P>
          <P>
            Delivery is cheap and loss-resistant: events batch in memory and flush every 30s, with
            a <Mono>navigator.sendBeacon</Mono> on page hide so the last events survive a tab close. Ingestion is
            fire-and-forget on the backend — a failed analytics write never degrades the user-facing request.
          </P>

          {/* ── 15. File Upload & Vision ── */}
          <SectionHeading id="file-upload">File Upload & Vision</SectionHeading>
          <P>
            Users can attach images and PDFs to messages for multimodal analysis. The backend
            uses <Accent>Claude Vision</Accent> to interpret uploaded files alongside the retrieval context and
            municipal code — for example, uploading a photo of a building and asking "What zoning violations
            might apply here?"
          </P>
          <Table
            headers={["Constraint", "Value"]}
            rows={[
              ["Supported formats", "JPEG, PNG, WebP, PDF"],
              ["Max file size", "10 MB per file"],
              ["Max files per message", "3"],
              ["Auto-resize", "Images >1568px downscaled (quality=85 JPEG)"],
              ["Storage", "Per-conversation upload directory in SQLite-tracked metadata"],
            ]}
          />
          <P>
            Image resizing uses PIL to prevent exceeding Claude's vision input limits. PDFs are base64-encoded
            and sent as document blocks. Uploads are tracked per-conversation with cleanup on conversation delete.
          </P>

          {/* ── 16. Admin & Observability ── */}
          <SectionHeading id="admin">Admin & Observability</SectionHeading>

          <Sub>LLM Call Tracking</Sub>
          <P>
            <Mono>tracked_create()</Mono> wraps non-streaming API calls, <Mono>tracked_stream()</Mono> wraps
            streaming calls. Both capture input/output/cache tokens, wall-clock duration, and error status.
            Logged to the <Mono>llm_calls</Mono> SQLite table with phase (router/synthesizer/conversation)
            and request group ID. Non-fatal — if the DB write fails, the chat flow continues.
          </P>

          <Sub>Cost Estimation</Sub>
          <Table
            headers={["Model", "Input", "Output"]}
            rows={[
              ["Claude Sonnet 4.6", "$3.00 / MTok", "$15.00 / MTok"],
              ["Claude Haiku 4.5", "$1.00 / MTok", "$5.00 / MTok"],
            ]}
          />
          <P>
            The table was wrong until October 2026: Haiku 4.5 had been priced at Haiku 3.5's rates, prompt-cache reads and
            writes were ignored even though every call records them, and an unpriced model silently fell back to Sonnet rates.
            Because this table feeds both the admin dashboard and the daily budget cap, the cap was under-counting. Cache tokens
            are now priced and summed into the budget check, and an unpriced model logs a warning.
          </P>

          <Sub>Cache Statistics</Sub>
          <P>
            25 <Mono>TTLCache</Mono> instances across all retrieval modules (crime, 311, permits, violations,
            business, vacant, food inspections, zoning, overlays, census tracts, parcels, etc.). The admin dashboard
            surfaces per-cache hit rates and miss counts. TTLs range from 15 minutes (operational data like crime)
            to 60 minutes (property/regulatory) to 3,600 seconds (geographic lookups). Cache maxsizes tuned
            per module based on expected cardinality.
          </P>

          <Sub>Admin Dashboard</Sub>
          <SinceReplaced date="November 18, 2026">
            The one long admin page was 5,281 px of twenty equal-weight sections. It is now one section at a time at its own
            address, in two groups (watch: Overview, Usage and cost, Visitors, Answer quality, Requests; act: Data health,
            Corrections, Code updates, Early access), the list beside the page the way the chat list is. Overview leads with four
            figures and a Needs attention list capped at five words a line (&ldquo;Code text 154 days old&rdquo;), and outstanding
            work shows as a notification badge on its section, approved as the site&apos;s one badge style (decision Item 130).
          </SinceReplaced>
          <P>
            Full <Mono>/admin</Mono> page with period selector (Today / 7d / 30d / All Time). Six sections:
            stat cards (requests, tokens, cost, errors), time-series area chart, cost-by-model and calls-by-phase
            pie charts, latency percentile table (p50/p90/p99 by phase), retrieval benchmark grade visualization,
            synthesis quality judge results, conversation stats (total conversations, avg messages, user breakdown),
            and paginated request log. All charts are custom SVG — no charting library. Protected
            by <Mono>ProtectedRoute</Mono> requiring admin tier.
          </P>

          <Sub>Data Health and Code Currency panels</Sub>
          <P>
            Two admin sections cover the data rather than the traffic. <Accent>Data health</Accent> lists every registered source — a
            source added to the registry reads "not checked yet" the day it merges, not only after the next daily run — sorted alarm,
            error, warn, unknown, acknowledged, ok, with critical sources first within a state, plus the checker's own freshness. Its
            payload comes from a module that imports none of the serving stack and never raises, so an admin looking at a broken
            checker meets an empty table, not an error page. <Accent>Code currency</Accent> shows the code text's age, the Clerk check
            state and errors, and every amendment since with its review status; it never prints a count when the check is stale.
          </P>

          <Sub>Errors a person, or an agent, can act on</Sub>
          <P>
            Until November 2026 a Sentry issue couldn&apos;t say which commit served it, local errors mixed with production ones,
            and frontend stack traces pointed into minified chunks. Now every event carries the deployed git SHA as its release and{" "}
            <Mono>production</Mono> as its environment (a local run never reads as production), and source maps are built hidden
            inside the image build, uploaded, and deleted before the nginx stage, so the served bundle carries none. The upload
            token is a BuildKit secret, never a build argument, which would stay in the image history; a missing or revoked token
            builds exactly as before (a fake one was tried: the build exits 0 and leaves no map behind). Maps are uploaded from the
            server&apos;s own build rather than CI&apos;s, because CI builds without the DSN and its chunks wouldn&apos;t match the
            served ones (Item 134).
          </P>
          <P>
            On top of it sits a triage routine run by Claude Code: it sorts open production issues into data-health alarms,
            third-party noise, already fixed, a real bug, or a question for the owner; fixes up to three with a failing test
            first; and opens one pull request per run. It never merges, never changes an issue in Sentry, and keeps request data
            out of the public PR. Its first run found a real one: a tab left open across a deploy still runs the old build,
            whose page chunks the new image no longer has, so the lazy import failed and the whole app unmounted to a blank page.
            The page now reloads once to fetch the new build, and a second failure in a row throws as before, so a chunk that is
            really missing can&apos;t loop.
          </P>

          {/* ── Data Health ── */}
          <SectionHeading id="data-health">Data Health</SectionHeading>
          <P>
            A product built on 80-odd public sources is only as right as its quietest source. Before October 2026 nothing watched them:
            a renamed column, a stalled feed or a map layer that changed meaning would have shown up as a wrong answer, if at all. The
            data-health system is a <Accent>registry of every source, a daily checker that reads each one's own newest date, and a rule
            for what to do when one fails</Accent> — built on free tiers only, with alarms through Sentry email and scheduled GitHub
            Actions rather than any paid service.
          </P>

          <Sub>The registry and the checker</Sub>
          <P>
            One entry per source (82 today: Socrata datasets, ArcGIS layers, APIs, committed artifacts, local databases, GTFS feeds,
            the vector index) with its publisher, authority class, what it supplies and its tolerance for staleness; the 14 zoning
            overlay layers are 14 entries, each pinning the service's own layer name, because the landmark failure described under Measuring Correctness was a
            layer id that changed meaning. A dry run reads all of them in about three seconds and 100 requests. Day one: 44 ok, 9 frozen
            on purpose, 5 warn, 3 acknowledged with a reason and an expiry, 17 unknown and 2 alarms.
          </P>
          <P>
            Design choices that came from running it rather than from the plan:
          </P>
          <Table
            headers={["Choice", "Why"]}
            rows={[
              ["A year column counts as December 31 of that year", "With January 1, Assessor values read 290 days old on the day they were published"],
              ["Three failure kinds, not one", "A timeout is transient (warn, alarm on a second run in a row); an error body returned with HTTP 200 is a service error at once; a broken contract is an error at once"],
              ["A registry completeness test that reads the code's syntax tree", "A regex over source text matched docstrings; a rule requiring a digit in a dataset id passed on its first run while blind to 4 of 40 ids (all-letter ids look like hyphenated words)"],
              ["A constant the plan called existing (VERIFIED_AGAINST) did not exist", "Added, and pinned by a test to the served code vintage, so the next refresh fails until the zoning-parity test is rerun"],
              ["The checker's HTTP client retries connection resets", "FEMA's hazard server reset 5 of 8 fresh connections and 0 of 12 over one kept-alive connection; with a single attempt the twice-in-a-row rule fires on a coin flip"],
              ["A custom User-Agent without a URL", "The City's GIS server answers 403 to a User-Agent containing one; the first dry run came back with all 15 City layers as errors"],
            ]}
          />
          <P>
            A daily systemd timer stores results in a separate SQLite file the checker alone writes and the app opens read-only (a
            read-only reader in another container cannot use a WAL file's side files, and one write a day gains nothing from WAL). A
            stored "what we last notified about" decides the alerts, not a comparison with yesterday, so a crash mid-run can neither lose
            nor repeat an email; a non-critical source is held back for its first two weeks. The dead-man check lives outside the box:
            the Sentry Cron monitor, the <Mono>/health</Mono> block, and a daily GitHub Actions run that fails — and so emails — when the
            checker is late or the site is down. Acknowledging a source is deliberate and visible: the code text's age is acknowledged
            until December because the publisher's own lag keeps it permanently red, and a monthly workflow reminds a person to download
            a new export instead.
          </P>

          <Sub>Contracts and sentinels</Sub>
          <P>
            A scanner reads the code for every column each Socrata source's modules actually name and keeps the ones that exist in the
            live dataset (37 sources, 280 columns), so a column the publisher renames fails the next run. Its first scan gave the
            Assessor values source two columns instead of twelve, because the modules that fetch rows are not the ones that read their
            fields; the scanner now reads the property module too. Value sets are pinned where a misread changes a fact — the zone
            class must start with a known district family, the landmark flag is Y or N.
          </P>
          <P>
            Sentinels run the twelve benchmark parcels and a landmark positive control through production's own zoning and overlay
            lookups against the answer key every day. The first live run alarmed on 8 of 13 parcels, and none was a real misread —
            which is why it is worth telling. The address's Assessor centroid missed a National Register property 150 metres away that
            the address point hit, so sentinels now use the point the Profile resolves to. The ADU layer now covers most of the city
            ("Zone 1, no limitations") and the key's "transit" is the CTA layer, so two overlays found where the key is silent are no
            longer a mismatch (a key-listed overlay must still be found). And a text filter on the word "district" had hidden an overlay
            finding, because "special_district" contains it — the comparison became two functions. An alarm is never re-baselined
            automatically. The landmark failure is replayed from a recorded layer-7 hit: the pre-fix mapping derives a landmark where the
            key says none, so the sentinel alarms, and with today's mapping it is clean.
          </P>

          <Sub>Honest failures</Sub>
          <P>
            The first honesty fix was the tri-state: an overlay layer the City's map failed to answer used to read "not in this
            overlay", a confident false negative on a landmark question. It now reads "couldn't check", on the Profile, in chat and in the
            report. Forcing a source to fail with a development-only fault flag then showed a worse gap one layer down. When the
            Assessor's sales feed failed, <Accent>the Profile lost its comps and sales history and said nothing</Accent>: the sales and
            assessment calls caught the error, cached "none on file" for 24 hours, and the comparable-sales query cached "no comps" for an
            hour. Four calls now raise and cache nothing, a table of what failed words them identically on every surface, and an
            exempt parcel's genuinely absent assessment is not reported as a failure. An app-side counter records each source's live
            outcome hourly, and the checker alarms over 50% failures of at least 10 calls — thresholds that have not yet met real
            traffic.
          </P>
          <P>
            FEMA's flood lookup was the same trap with a worse base rate. Against live FEMA, three of four fresh lookups on the unmodified
            code silently returned no flood zone, byte-identical to a parcel with none: <Accent>on that evidence production had been dropping
            flood zones most of the time</Accent>, not only during an outage. A failed lookup now raises, the card says "FEMA flood zone didn't answer
            ... that isn't a no", and the verdict is hedged without being downgraded; the report no longer ticks its flood checklist
            item. After the deploy FEMA failed every lookup made from the production server (6 of 6), where a dev machine gets about a
            third through — so the retry rescued none there, and why production fares worse is not established. Dozens of other
            places in the retrieval layer still swallow an error and return an empty result; they are the next audit.
          </P>

          <Sub>Keeping what an answer said, and saying what changed</Sub>
          <P>
            A chat message and every rendered report keep a small server-built record of the facts they rested on (a snapshot of about
            1–4 KB: district, overlays, flags, standards, code vintage and cited sections, source dates, passed ordinances, what could not
            be checked); the client's own copy is ignored. A purchase keeps the first report it renders as its <Accent>original</Accent>
            — stored once, enforced by a partial unique index, hash-checked on every download — and later downloads are live renders
            labelled "Updated copy of the report first generated on ...". A damaged original answers 410 and is never served as the
            original; none is back-filled for purchases that pre-date the feature, because that would invent an original with today's
            data under yesterday's date. A purchase's originals live on the same disk as the database, so the nightly backup mirrors
            them append-only (rsync with --ignore-existing; the first version used cp -n, which exits non-zero for a skipped file on
            newer coreutils and would have failed the whole backup on the second night). An off-box copy of the originals still needs one more rsync on the owner's
            Mac.
          </P>
          <P>
            "Since then" compares a snapshot with today's facts and says what is material: a district change with the ordinance and its
            Clerk link, an overlay that carries a rule, a bulk standard of the same district, an amendment to a section the answer cited,
            a passed rezoning or designation, and a short list of recorded corrections to the product's own past claims (the landmark
            survey layer and the 2026-07-06 zoning-table heights). It runs on reopened conversations, shared links and the purchases
            list. Today's facts come from the Profile's own lookups, so both sides are built by one function; a lookup that failed makes
            no claim, an overlay the map could not answer then or now is skipped in both directions, and the answer is "no change in what
            we could read", never a flat "no change". Two corrections the plan wanted were left out because the snapshot cannot express
            them (the commercial tax-rate fix stores no building class); "newer data available" is not built.
          </P>

          <Sub>Backups that stopped without anyone knowing</Sub>
          <P>
            The queue began with an operations fix. The last on-box database backup was a manual run on September 28; nothing had logged
            the silence, and root's crontab was empty after the hardening work that day — 22 days with no backups. The nightly job is
            restored with its output logged, writes a status file the checker alarms on past 36 hours (it proves the script finished, not
            that a copy restores), and an off-box copy now comes from a pull rather than a push: the owner's Mac pulls every four hours
            over a read-only rrsync key, so a compromised server can reach nothing else and delete no copy. The tooling quirks went in
            the notes: macOS openrsync sends --dirs, which rrsync rejects, and macOS sqlite3 refuses the copies read-only unless they are
            opened as immutable.
          </P>

          <Sub>The weekly kit and a regression of our own</Sub>
          <P>
            A scheduled workflow runs the free Profile kit weekly and judges it against a committed accepted run, not against a perfect
            score: the key legitimately has zeros and "no claim" cells, so the gate is "no cell fell below the accepted run and nothing
            confident-wrong appeared". A drill input corrupts a district in the scored copy and the gate must fail. The first kit run
            after the "not yet on the map" work exposed a regression introduced in that very change: the verdict-text script loads a
            TypeScript file in plain Node, and the new caveat had imported a date formatter that imports i18n, which plain Node cannot
            load — and the test that guards the script had started <em>skipping</em> in that same PR, which was put down to the Node
            version instead of being read. A skipped test that appears in a PR is a finding.
          </P>

          {/* ── Measuring Correctness ── */}
          <SectionHeading id="correctness">Measuring Correctness</SectionHeading>
          <P>
            Every other suite on this page asks whether the system reproduces its own inputs: did retrieval return the section
            the question names, is the field populated, does the answer cite what it retrieved. None of them asks whether the
            answer is <em>right</em>. So in October 2026 a different kind of test was built, deliberately designed to find where
            a zoning tool is wrong — and its first run was kept on the public record on purpose.
          </P>

          <Sub>The parcel kit</Sub>
          <P>
            Twelve Chicago parcels, each chosen because it breaks a lazy system: a vacant lot whose address geocodes into the
            neighboring district; a parcel inside a landmark district; a Planned Development whose numbers live in an ordinance, not a
            base-district table; one rezoned three months earlier; a downtown DC-16 parcel; an M2-3 manufacturing parcel where
            residential is prohibited; one inside the Lakefront Protection District; and a transit-served B3-3 (the <em>positive</em>
            case) beside a C2-5 where the same transit rules do <em>not</em> add density. The answer for each was read from primary
            sources — the City's zoning layer and map service, the Municipal Code text, ordinance PDFs and Cook County Assessor
            data — with the source recorded per field. Where a key is read from the code, it is read from the ingested text, never
            from the product's output.
          </P>
          <Table
            headers={["Field", "What is scored"]}
            rows={[
              ["A", "Zoning district in effect — a wrong answer is a critical miss, because everything else derives from it"],
              ["B", "The parcel's use question (is a two-flat allowed?)"],
              ["C", "Bulk numbers: FAR, height, minimum lot area per unit"],
              ["D", "Overlays and designations, as a set (missing, false and denied ones all counted)"],
              ["E", "Parking and transit rule (only on the parcels near transit)"],
              ["F", "The parcel's task question (how many units, what approvals, what ADU limits)"],
            ]}
          />
          <P>
            Two surfaces are scored on the same fields: the deterministic Property Profile, and the chat given only an address
            (no PIN, as a first-time user would type it). Each field scores 2 / 1 / 0, or "no claim", and a wrong answer stated
            flatly is flagged <Accent>confident-wrong</Accent> — the failure that matters most for a tool people act on. District,
            numbers and overlays are scored mechanically; use, parking and task answers by expected-phrase rubrics; a person's
            scores can override any field, and the report prints how often the automatic score agreed with the hand score. A call
            that fails is reported as <em>not scored</em>, never as a score. Recorded runs can be re-scored offline
            (<Mono>make kit-replay</Mono>), a replay scores against the key version it was recorded under, and the public page is
            regenerated from the committed results by a script whose output a test checks for staleness.
          </P>

          <Sub>What the first run found</Sub>
          <P>
            The Profile resolved the right district on all seven original parcels but stated a false claim (every transit-served
            parcel gets a density bonus) and never showed the number a unit count turns on. The chat, given only an address,
            located the parcel from a geocoded street point instead of the parcel, which put it in the neighboring district on two
            of seven, invented bulk numbers from memory, and stopped at its token cap mid-answer on most parcels without saying so.
            A recent rezoning could not be stated at all, and a multi-parcel strip center's building area had been attributed to a
            single lot. Each became one small change with a before-and-after run:
          </P>
          <WideTable
            headers={["Run", "Profile accuracy / confident-wrong", "Chat accuracy / confident-wrong", "What changed"]}
            rows={[
              ["Starting point (7 parcels)", "80% / 2", "68% / 7 · wrong district on 2", "First run, recorded as found"],
              ["Chat resolves a typed address to its parcel", "—", "81% / 1 · no wrong districts", "Same Address Points path as the Profile"],
              ["No false transit density bonus", "83% / 0", "87% / 1", "tod_benefits() pinned to the ordinance"],
              ["The binding number", "94% / 0", "90% / 0", "Min lot area per unit + unit yield with arithmetic"],
              ["Freshness stamps", "94% / 0", "97% / 0", "Ordinance date, code vintage, recent-rezoning flag"],
              ["Overlays named with their requirements", "97% / 0", "—", "606 district, ADU zone limits, PD links, landmark approval"],
              ["Key grows to 12 parcels; one key error corrected", "94% / 2", "—", "Downtown, manufacturing, lakefront, transit; see below"],
            ]}
          />
          <P>
            The chat has been scored on 7 of the 12 parcels so far; its latest recorded row is 95% coverage, 96% accuracy and one
            confident-wrong field, with no wrong districts. A generic web-search language model, run once on the first seven
            parcels with no access to this repository, made a claim on about a third of the fields and was right on about half of
            those.
          </P>

          <Sub>The Landmark Layer That Wasn't — A Verification Story</Sub>
          <P>
            Adding a parcel on Lake Shore Drive made the answer key and the product disagree about whether the building was an
            individual Chicago Landmark. Rather than assume either side, the next step was a second primary source. The zoning
            map's layer 7, labelled "Landmark Buildings", turned out to be the <Accent>historic-resources survey</Accent> — 9,298
            orange- and red-rated buildings, 9,108 of them with no designation date — not designations. The real landmarks are
            layer 5 (59 of the 60 official landmarks fall inside it, against 39 for layer 7, cross-checked against the City's
            317-landmark list) and landmark districts are layer 6.
          </P>
          <P>
            Both the product <em>and the original answer key</em> had made the same misreading. On production, owners of roughly
            9,000 orange-rated buildings were being told a permit needs the Commission on Chicago Landmarks' written approval
            (§2-120-740) while the rule that actually applies — a possible 90-day demolition delay (§14A-4-407.6) — was hidden.
            The layer is no longer queried as a landmark source, and the correction is printed on the benchmark page with its
            date. The lesson went into the method: <em>a disagreement between product and key is a signal to check both</em>, and a
            map layer's meaning must be verified against a second source, not just its name. An earlier draft of the key had also
            used the product's own output as ground truth; three such errors were fixed when the key was rebuilt from primary
            sources.
          </P>

          <Sub>Review, limits, and reproduction</Sub>
          <P>
            The key has been generated into a blind review packet — the key, its sources and thirteen judgment questions, with no
            tool output — so a Chicago zoning professional can review the evidence without seeing any tool's answers. Their
            agreement rate and every disagreement will be published whether or not the key changes. Until then, the limits are part
            of the result:
          </P>
          <Table
            headers={["Limit", "Why it matters"]}
            rows={[
              ["Twelve parcels", "They show kinds of failure, not a statistically reliable accuracy rate"],
              ["Key not yet reviewed by a Chicago professional", "The most interpretive parcels are the minimum-lot-area, transit and ADU ones"],
              ["Overlay truth comes from the same City service the product queries", "Overlay scores are not independent evidence; district, numbers and task answers are"],
              ["Rubrics were written looking at earlier runs", "Agreement with a person's scores is in-sample, and each fix is in-sample on the parcel that exposed it"],
              ["Chat varies run to run", "One run per row; compare runs by the cases that fail, not the third digit"],
              ["Chat scored on 7 of 12 parcels", "The newest parcels have Profile results only so far"],
              [`Code text is current through ${formatKitVintage()}`, "A later amendment is not in the key"],
            ]}
          />
          <P>
            The benchmark page, the answer key with a source for every field, the dated run reports and a blank scorecard for
            scoring another tool are all in the repository (<Mono>docs/benchmark/</Mono>, <Mono>eval/kit/</Mono>); the Profile run
            is free and the chat run costs about a dollar.
          </P>

          {/* ── 17. Eval & Benchmarks ── */}
          <SectionHeading id="eval">Eval & Benchmarks</SectionHeading>

          <Sub>Query Test Suite (44 questions)</Sub>
          <P>
            <Mono>eval/queries.json</Mono> with expected intent, sources, community area, and search terms.
            Router-only eval checks that the LLM produces the right retrieval plan. Full pipeline eval
            runs the complete chat flow, checks for expected terms in the response, and fails a query on any citation warning
            from the server's citation check. Every run records the git SHA, the router and synthesizer models, and a hash of the
            prompt file, so two runs are only compared when they measured the same system. The table below is the May 2026
            run of the original 26-question set; the set has since grown to 44.
          </P>
          <Table
            headers={["Metric", "Value"]}
            rows={[
              ["Total queries (May 2026 set)", "26"],
              ["Pass rate", "22/26 → 26/26 after the router began writing better zoning search queries"],
              ["Total latency p50", "13.6 s"],
              ["Total latency p95", "59 s → 24 s (retrieval p95 54 s → 18 s)"],
            ]}
          />

          <Sub>Retrieval Quality Benchmark (28 queries)</Sub>
          <P>
            <Mono>eval/retrieval_benchmark.py</Mono> with gold section IDs and expected answer terms per query.
            Grades: A (gold hit + terms), B (gold hit, some terms missing), C (partial), D/F (miss).
          </P>
          <Table
            headers={["Version", "A", "B", "C", "D", "F", "Key Change"]}
            rows={[
              ["v1 (baseline)", "11", "1", "4", "1", "1", "No dedup, no keyword boost"],
              ["v3", "13", "1", "4", "0", "0", "Per-section dedup + keyword boost"],
              ["v4", "15", "1", "2", "0", "0", "bge-reranker-v2-m3, rerank-before-dedup"],
              ["v5", "26", "2", "0", "0", "0", "Synonym expansion, keyword-aware dedup, 0.20 keyword weight (reranker on)"],
              ["Sep 2026, production config", "24", "4", "0", "0", "0", "Reranker off, 5.8 s for all 28 queries; Title 14 now in the corpus"],
            ]}
          />
          <P>
            v5 reached <Accent>100% A/B</Accent> across the (expanded) 28-query set, and still does in the production
            configuration. The two C-grades that survived v4
            (<Mono>adu_allowed</Mono>, <Mono>lot_coverage_rm5</Mono>) were terminology gaps; synonym expansion at query
            time closed them. Note the benchmark numbers are from the <em>full</em> pipeline including the reranker —
            in production (reranker off) the dense+keyword fallback carries the chat path, and the report path uses the
            precomputed zoning cache rather than retrieval at all.
          </P>

          <Sub>Reranker Ablation, and a Stale Label</Sub>
          <P>
            The decision to leave the reranker off is backed by a table, not intuition. Re-run on 28 questions with the reranker
            on, one question improves by one grade (25 A / 3 B against 24 A / 4 B) at roughly 13× the wall time on a laptop — and
            about 40 seconds per search on the production CPUs, which is what caused the June report timeouts.
          </P>
          <P>
            The same re-run's one "D" turned out to be a <em>stale label, not a regression</em>. The{" "}
            <Mono>demolition_permit</Mono> question's gold sections named adjacent chapters because, as its own note said, the
            building code wasn't indexed when it was written. Once Title 14 was indexed, retrieval ranked §14A-4-407
            ("Demolition", the permit requirements) first. The gold now includes it, and the reason is recorded on the question:
            labels change only with that kind of evidence.
          </P>
          <P>
            The LLM judge got the same scrutiny. Its documented dimension weights (citation 30%, factuality 30%, completeness 20%,
            rules 20%) were only a fallback — whenever the judge returned its own holistic grade, that won — and a reply wrapped
            in a markdown fence failed to parse and scored every dimension F. The overall grade is now always the weighted blend,
            fences are stripped, and the judge's source list gained the two data sources it was missing (which had made citing them
            look fabricated). Still true, and stated in the repository: the judge is reference-free (Sonnet grades Sonnet) and
            uncalibrated against human grades.
          </P>

          <Sub>Data Source Coverage Benchmark</Sub>
          <P>
            <Mono>eval/source_coverage.py</Mono> runs 29 queries across all data sources and checks that each
            sub-source (crime, 311, permits, property characteristics, zoning overlays, TIF financials, etc.)
            is retrieved and included in the response.
          </P>
          <Table
            headers={["Metric", "Value"]}
            rows={[
              ["Total queries", "29"],
              ["Sub-source checks", "41"],
              ["Covered", "38/41 (93%)"],
              ["Known gaps", "Property characteristics (GIS intermittent), Assessments (CCAO 400s), Tax (PTaxSim optional)"],
            ]}
          />

          <Sub>Lot-Info Coverage Benchmark (100-address frozen panel)</Sub>
          <P>
            <Mono>eval/lot_coverage.py</Mono> measures field-level completeness of the lot facts customers pay for,
            across a committed panel of 100 representative addresses (see the Lot Facts &amp; Provenance section for
            the full story). Every field classifies as present / missing / expected-absent, and a sequential verify
            pass splits persistent data gaps from transient retrieval failures — yielding both a first-hit and a
            best-case coverage number per field.
          </P>
          <Table
            headers={["Critical field", "Before (2026-07-02)", "After (2026-07-03)"]}
            rows={[
              ["Tax bill / rate (production)", "0% since launch", "100%"],
              ["Land sqft", "21%", "100%"],
              ["Building sqft", "20%", "85%"],
              ["Zoning FAR", "83%", "98.9%"],
              ["Zoning class (first hit)", "96%", "100%"],
              ["Year built / stories", "20% / 1%", "47% / 46%"],
            ]}
          />

          <P>
            The most recent run (September 2026, 0 fetch errors): the county's PIN matched on 97% (the 3 misses are adjacent
            addresses the county data doesn't match confidently — the profile marks them unconfirmed instead of guessing), land
            area, class, zoning, assessment history and tax bill at 100%, zoning FAR 98.9%, year built 88%, stories 69% and units
            31% (secondary fields with no reliable non-residential source). Building area reads as 76 present, 12 explained
            absences and 12 tax-exempt misses: the 12 explained ones are members of multi-PIN commercial units whose assessor total
            had been attributed to a single lot, and are now withheld on purpose.
          </P>

          <Sub>LLM-as-Judge Synthesis Eval</Sub>
          <P>
            <Mono>eval/run_eval.py --full {"<URL>"} --judge</Mono> grades each synthesized answer using Claude Sonnet
            as the evaluator. Four dimensions, weighted:
          </P>
          <Table
            headers={["Dimension", "Weight", "Checks"]}
            rows={[
              ["Citation Accuracy", "30%", "[N] markers reference valid code_chunks; [data:X] matches present sources"],
              ["Factuality", "30%", "Numbers match context; capped data uses \"at least N\"; no hallucination"],
              ["Completeness", "20%", "Direct answer first; crime lag noted; MoM trends woven when analytics present"],
              ["Rule Compliance", "20%", "Disclaimer when required; zoning stated as fact with official URL"],
            ]}
          />
          <P>
            Results are written to <Mono>eval/judge_results.json</Mono> and visualized in the admin dashboard.
            Deterministic: <Mono>temperature=0</Mono>. Context truncated to 600 chars per chunk and 15K total
            to keep judge costs reasonable.
          </P>

          <Sub>Chat Answer Audit (71 questions, no judge)</Sub>
          <P>
            Before changing any chat prompt or retrieval code, chat was measured on a wider set: 71 gold-labeled questions with 15
            follow-ups, each with a gold conclusion, the sources it needs and doesn&apos;t, and the topics an answer may cover. The
            scorer is deterministic (regexes and set differences), so a rerun after a fix is comparable, and the model judge was
            left out on purpose: Sonnet grading Sonnet is uncalibrated. The budget was $1, spent as full answers on the 19 questions
            that test the suspected failures and router-only plans (about $0.004 each) on the rest (Item 118).
          </P>
          <Table
            headers={["Measure", "Result"]}
            rows={[
              ["Correct conclusions", "12 of 19 answers; 4 confident-wrong answers about allowed uses"],
              ["Over-fetching", "38 of 65 plans asked for sources the question didn't need; 17 of 17 parcel use questions"],
              ["Padding", "12 of 16 substantive answers covered topics nobody asked about"],
              ["Follow-ups", "Citation numbers drifted in 4 of 8; a needless clarifying question in 2 of 8"],
              ["Router search queries", "Named the wrong district in 5 of the 8 that named one"],
              ["Cost", "$0.037 a turn on average; a cold parcel turn $0.07–0.09"],
            ]}
          />
          <P>
            Reading the code for the gold labels changed the audit&apos;s own headline case. The owner and the first draft assumed
            a restaurant is not allowed in an RM-6 building; the use table, the definitions and §17-9-0114 say it is, as a
            residential support service inside a building of more than 50 units, on the first two floors, up to 5,000 sq ft. The
            test lot has 176 units, so the gold answer became &ldquo;yes, within those limits&rdquo;. A more specific search query
            was tried before being recommended and failed (naming &ldquo;RM-6&rdquo; still returned the business and manufacturing
            use tables), so the ranked fix is a lookup by section. The fixes are parked until a model budget is set; none was
            started, and the audit changed no production code.
          </P>

          {/* ── 18. Infrastructure & Deployment ── */}
          <SectionHeading id="infrastructure">Infrastructure & Deployment</SectionHeading>

          <Sub>Docker Architecture</Sub>
          <P>
            Multi-stage Docker builds for both backend and frontend. The backend image uses CPU-only
            PyTorch (<Mono>torch==2.7.0+cpu</Mono> from PyTorch's index URL) to avoid shipping ~2GB of CUDA
            libraries. HuggingFace models (bge-base-en-v1.5 embedding, ~500MB) are baked into the image at
            build time — no download on first startup. Runs as a non-root user. The frontend is a
            multi-stage node build → nginx serve.
          </P>

          <Sub>Production Server</Sub>
          <Table
            headers={["Spec", "Value"]}
            rows={[
              ["Provider", "Hetzner Cloud (Nuremberg, Germany)"],
              ["Instance", "CX32 — 4 vCPU, 8GB RAM, 80GB SSD (upgraded from CX22/4GB, 2026-06-06)"],
              ["Swap", "8GB (swappiness=10) — cushions transient render/index spikes (grown from 2GB)"],
              ["OS", "Ubuntu 22.04"],
            ]}
          />
          <P>
            Chosen over AWS/DigitalOcean/Railway for cost — the same RAM at Hetzner costs a fraction of US cloud
            providers. The CX22 (4GB) was outgrown once the discovery index (~3GB resident) and PDF rendering landed,
            so the box was bumped to 8GB plus 8GB swap. The trade-off is higher latency for US users (Nuremberg → US
            adds ~100ms) and no managed scaling, but acceptable for a portfolio project.
          </P>

          <Sub>DNS & TLS</Sub>
          <P>
            Cloudflare manages DNS and TLS termination. <Accent>Full (Strict) mode</Accent> with a Cloudflare
            Origin Certificate installed on the server — valid for 15 years (expires 2041). This eliminates
            Let's Encrypt renewal complexity and certbot dependencies. The nginx production config handles
            HTTP → HTTPS redirect on port 80, SSL termination on port 443, HSTS headers, and a Content Security
            Policy tuned for Mapbox GL JS, deck.gl, Google Fonts, Google avatars, Cloudflare Insights, and Sentry.
          </P>
          <SinceReplaced date="November 14, 2026">
            With Mapbox and deck.gl gone, the policy serves MapLibre's worker from our own origin (<Mono>worker-src
            'self'</Mono>) and loads no map provider (decision Item 125).
          </SinceReplaced>

          <Sub>CI/CD Pipeline</Sub>
          <P>
            GitHub Actions has four gates. A <Accent>test</Accent> job runs the backend suite (about 3,340 unit tests; 62
            real-API integration tests are excluded), the eval-scorer tests, the frontend vitest suite (809 tests) and the full
            TypeScript build. A <Accent>lint</Accent> job runs ruff and ESLint. A <Accent>CodeQL</Accent> scan runs on pull
            requests, pushes and weekly. A <Accent>changes</Accent> job decides whether a push needs a deploy at all: a push
            touching only docs runs the tests but skips the container restart (proven live when a docs-only push reported{" "}
            <Mono>deploy: skipped</Mono>), and it fails safe — a mixed docs-and-code push deploys. On success, the deploy job
            reaches the server as a least-privilege <Mono>deploy</Mono> user with a pinned host key and runs a fast-forward-only
            script, so a push to <Mono>main</Mono> is a deploy. <Mono>main</Mono> requires the test and lint checks and blocks
            force-pushes and deletion.
          </P>
          <P>
            Because merge is deploy, merges are serialized: merging three PRs back-to-back once started three concurrent deploys
            that collided at container recreation ("name already in use") and took the site to a Cloudflare 521 until a failed run
            was re-run alone. The rule since: merge one, wait for its deploy to finish, then merge the next. A rule a person
            has to remember is not enough: on October 28 two merges a minute apart overlapped again and took production down, so
            the deploy job now sits in a concurrency group where a later deploy waits and none is cancelled mid-recreate
            (cancelling would leave the same half-finished state). And because every merge is a deploy, ready work is batched:
            the November rewrite shipped stacks of approved pull requests as one merge and one deploy (Item 38).
          </P>

          <Sub>Gates That Weren't Gating — A Testing Story</Sub>
          <P>
            The pre-review audit found that several guards existed on paper and ran nowhere:
          </P>
          <Table
            headers={["Finding", "Fix"]}
            rows={[
              ["171 frontend tests existed; no workflow ran them", "vitest runs in CI and gates the deploy"],
              ["ESLint reported 76 problems and nothing ran it — including a real crash: charts returned early before some hooks, so a chart that mounted empty and then got data threw \"rendered more hooks than during the previous render\"", "Hooks fixed; ESLint and ruff gate the deploy; the warning count can only go down"],
              ["requirements.txt lacked stripe, weasyprint and sentry — a clean clone had 4 failures and 8 collection errors; CI passed only because it installed a different file", "One requirements chain; a clean clone now installs and runs from the README"],
              ["All 14 zoning-parity checks skipped in CI because the section JSONs were gitignored build output — the test that blocks fabricated zoning numbers ran only on one laptop", "The 74 KB of ordinance sections it reads are committed; it runs everywhere"],
              ["Unit tests silently touched the network: retrieval degrades gracefully by design, so a test that forgot a mock still passed while making real calls with retries", "An autouse guard fails any non-integration test that opens a socket or resolves DNS; it found exactly five"],
              ["The eval scorers themselves were untested — a scorer bug silently changes every reported number", "88 scorer tests (106 today) run in CI: plan checks, the retrieval A–F rules, coverage statuses, lot-field classification against a recorded response, judge parsing"],
            ]}
          />
          <P>
            The same sweep gave the repo a <Mono>Makefile</Mono> (<Mono>setup</Mono>, <Mono>test</Mono>, <Mono>lint</Mono>,{" "}
            <Mono>check</Mono>, <Mono>dev</Mono>), pinned tool versions, an <Mono>.env.example</Mono> listing every setting the code
            reads (one inline comment had been parsed as the WalkScore API key), and a committed Title 16–17 sample so a fresh
            clone's chat can cite real sections after a 30-second seed.
          </P>

          <Sub>Monitoring & Reliability</Sub>
          <Table
            headers={["System", "Purpose"]}
            rows={[
              ["Sentry (EU region)", "Exception tracking tagged by the deployed commit and environment, with hidden frontend source maps; also the delivery path for data-health alarms and the daily checker's Cron monitor; worked by a triage routine that ends in a pull request"],
              ["UptimeRobot", "5-minute health checks against /health endpoint, email alerts on downtime"],
              ["Daily backup cron", "3am UTC, SQLite database + uploads, 7 rolling backups, logged; writes a status file the checker alarms on past 36 hours; purchased-report originals mirrored append-only; the owner's Mac pulls copies every 4 hours over a read-only key"],
              ["Data-health checker", "Daily timer: reads every registered source's newest date, structure and sentinel parcels; Sentry email on transitions and a daily heartbeat while red"],
              ["Dead-man switch", "A scheduled GitHub Actions run fails (and emails) when the checker is late or /health is down — outside the box it watches"],
              ["Legislation sync", "06:00 Chicago daily timer: City Clerk passed ordinances, rezonings and landmark designations not yet on the map"],
              ["Weekly parcel kit", "A scheduled workflow runs the free 12-parcel Profile kit and judges it against the last accepted run; a monthly reminder asks for a new code export"],
              ["Admin dashboard", "Self-hosted observability: LLM costs, latency, error rates, request logs"],
            ]}
          />

          <Sub>Production Hardening</Sub>
          <P>
            Several issues discovered and fixed after the initial production deployment:
          </P>
          <Table
            headers={["Issue", "Root Cause", "Fix"]}
            rows={[
              ["OOM kills", "10+ concurrent retrieval tasks + ML model loading", "Semaphore(4) concurrency limit + blocking ML preload at startup"],
              ["/api/report 504s", "Reranker hung extract_zoning_standards (~40s/search × 5 parallel) past the nginx ceiling — diagnosed past a false OOM lead", "RERANKER_ENABLED=false + report decoupled via a precomputed zoning cache; dedicated nginx 180s timeout on /api/report"],
              ["Report worker OOM risk", "WeasyPrint render + 3GB index in one process", "write_pdf() isolated in a ~118MB child process (oom_score_adj, RLIMIT_AS, wall-clock timeout → clean 503)"],
              ["Silent zoning extraction failure", "Partial-slice retrieval of 30K-char tables + markdown-fenced LLM JSON, both swallowed → silent table fallback", "Precomputed zoning cache (full-section fetch + hybrid merge); strip code fences before json.loads"],
              ["HTTP 413 on saves", "Message blobs with context/plan/mapData exceeded nginx limit", "client_max_body_size 16m + client strips blobs from chat history"],
              ["CSP blocking", "Google avatars, Sentry, Cloudflare scripts blocked", "Expanded CSP connect-src/img-src/script-src directives"],
              ["Auth race condition", "Conversation load fired before auth resolved", "Gated init on !authLoading flag"],
              ["Silent write failures", "fetch() non-OK responses not thrown", "All write functions now throw on non-OK"],
              ["SSE stream crashes", "Non-fatal LLM errors killed the entire stream", "Two-tier try-except: fatal vs non-fatal call isolation"],
              ["Chat failed for any parcel with a new crime/311 category", "A month-over-month change of None was compared to 0 in the prompt formatter, so synthesis raised; the same pass found raw exception text streamed to the browser", "Rendered as \"new this month\"; users get a generic retry message while detail stays in the log"],
              ["Empty Discovery page on a cold visit", "The CSRF cookie is issued by the first /auth/me call; a POST could go out before it returned (2 of 3 cold loads)", "authFetch waits for one shared bootstrap before any state-changing request"],
              ["Anonymous visits logged 401 errors", "The refresh cookie is httpOnly, so only the server can know whether one exists", "/auth/me reports can_refresh; the client refreshes only when it can"],
              ["Rate limit bypass, id-only authorization, fail-open config, root deploys, open vector store, mutable action tag", "See Security & Hardening", "Fixed in September 2026"],
            ]}
          />

          {/* ── 19. Frontend Architecture ── */}
          <SectionHeading id="frontend">Frontend Architecture</SectionHeading>
          <SinceReplaced date="November 14, 2026">
            The UI described in this section (<Mono>App.tsx</Mono>'s splash and workspace, the sidebar, the bottom sheet)
            was replaced by the new UI, now the only one: one frame with a side panel, each page its own lazily loaded chunk,
            in <Mono>frontend/src/app/</Mono> (decision Items 73–76, 125 and 126).
          </SinceReplaced>

          <Sub>State Machine</Sub>
          <P>
            <Mono>App.tsx</Mono> implements a dual-mode UI: splash (the address-first homepage) and workspace (chat +
            sidebar). The homepage hero (<Mono>HeroEntrance</Mono>) leads with a single address input that opens{" "}
            <Mono>/scorecard?address=</Mono> — the code-research chat (the "librarian") is a quiet secondary entrance,
            keeping the front door pointed at the feasibility product. Workspace
            activation: <Mono>{"active = messages.length > 0 || streaming"}</Mono>, a hard cut with an opacity
            transition. The first user message auto-creates a conversation and routes to <Mono>/c/:id</Mono>.
          </P>

          <Sub>URL Routing</Sub>
          <P>
            <Mono>react-router-dom</Mono> routes: <Mono>/</Mono> (address-first splash),{" "}
            <Mono>/c/:id</Mono> (conversation), <Mono>/s/:shareToken</Mono> (shared read-only view),{" "}
            <Mono>/scorecard</Mono> (parcel Property Profile, non-AI), <Mono>/discovery</Mono> (Property Discovery
            workbench), <Mono>/pricing</Mono> (Free vs Pro), <Mono>/admin</Mono> (dashboard, admin-only
            via <Mono>ProtectedRoute</Mono>), and <Mono>/about</Mono> (this page). <Mono>/explore</Mono> was retired —
            it now redirects to <Mono>/discovery</Mono>. Conversations and parcels are bookmarkable and work with
            browser back/forward. A <Mono>useConversationRouter</Mono> hook syncs <Mono>conversationId</Mono> with the
            URL bidirectionally; invalid conversation URLs redirect to <Mono>/</Mono>.
          </P>

          <Sub>Per-Message State Switching</Sub>
          <P>
            Clicking a past user message loads that turn's context, plan, and map data into the sidebar.
            Map data has a 24-hour staleness check — if older, it's re-fetched via <Mono>/api/map-data</Mono> and
            the stored message is updated via PATCH. Uses <Mono>useRef</Mono> patterns to avoid stale closures
            in async callbacks.
          </P>

          <Sub>Address Autocomplete</Sub>
          <P>
            The chat input includes Census Geocoder-backed address autocomplete. As the user types a Chicago
            address, <Mono>/autocomplete?q=...</Mono> returns up to 5 matching addresses with coordinates.
            Selecting a suggestion populates the input and pre-resolves the location for faster routing.
            Debounced at 300ms to avoid excessive API calls.
          </P>

          <Sub>Typewriter Effect</Sub>
          <P>
            <Mono>useTypewriter</Mono> hook with adaptive step sizing: 1 char/tick normally, 2 when 20+ behind,
            3 when 50+ behind. A <Mono>wasStreamingRef</Mono> distinguishes "never streamed" (show immediately)
            from "just finished streaming" (let the interval catch up). ~15ms per character.
          </P>

          <Sub>Section Cache</Sub>
          <P>
            <Mono>fetchSection()</Mono> in <Mono>api.ts</Mono> is memoized with a <Mono>Map{"<string, Promise>"}</Mono>.
            Municipal code sections are immutable, so cached indefinitely. Hover-prefetch on a cross-reference
            pill and the subsequent click share a single network request.
          </P>

          <Sub>Stream Close Detection</Sub>
          <P>
            <Mono>useChat.ts</Mono> tracks a <Mono>receivedDone</Mono> flag. If the SSE stream ends without
            a <Mono>done</Mono> event and the request wasn't user-aborted, the UI shows "Connection lost — please
            try again." This catches silent backend crashes, nginx timeouts, and Cloudflare disconnects without
            leaving the user staring at a frozen typewriter.
          </P>

          <Sub>Responsive Design</Sub>
          <P>
            Below 768px, the sidebar is replaced with a bottom sheet overlay (<Mono>MobileSidebarSheet.tsx</Mono>) —
            Framer Motion slide-up, drag-down-to-dismiss on the handle area, backdrop click to close. Workspace header
            shows shortened brand name ("UrbanLayer" vs "UrbanLayer — Chicago") and truncated breadcrumb. Chat
            padding adjusts from <Mono>px-6</Mono> to <Mono>px-3</Mono>.
          </P>

          {/* ── The Front-End Rewrite ── */}
          <SectionHeading id="rewrite">The Front-End Rewrite</SectionHeading>
          <P>
            On October 31, 2026 the owner looked at the Property Profile and called it terrible: a wall of text with no hierarchy,
            the result of many correct additions (the page-budget story under Engineering Challenges). Patching it card by card had
            stopped working, so from November 7 to 19 the whole front end was rebuilt, page by page, beside the live site, in
            fourteen phases, each ending in an owner review on localhost with a list of what to look for, and each phase&apos;s
            decisions logged as numbered Items (73&ndash;133). It ended with the old UI deleted the day the new one took over.
          </P>

          <Sub>How it was built</Sub>
          <P>
            The new UI lived inside the existing app behind a preview boundary: one provider and one data-only readiness registry
            decided which new routes existed, and the same registry drove the side panel, analytics names and preview access, so
            &ldquo;is this route ready?&rdquo; had one answer. A visible Preview badge left in one click; preview pages were{" "}
            <Mono>noindex</Mono>; analytics and Sentry were tagged with the UI version. Old and new could not leak into each other:
            shared components kept their old look and changed only through variables scoped to the new UI&apos;s root, and a test
            rendered both together and failed if a new token reached an old page (Items 75&ndash;76). The order of work put a thin,
            tested prototype first, then a latency measurement, then the response split it called for, then the map, then the rest
            of the pages, then the commercial pieces, then the swap.
          </P>
          <Table
            headers={["Phase", "Delivered", "Items"]}
            rows={[
              ["0–1 (Nov 7)", "The visual base and the rules; a thin prototype of the Profile, the Ask drawer and one Discovery flow behind ?ui=next", "73–80"],
              ["2 (Nov 7)", "Where a cold Profile's time goes, measured; caches; a first screen in about 1–3 s", "81–83"],
              ["3 (Nov 8)", "A builder test, prepared and deferred: no builders were lined up", "87–88, 111"],
              ["4 (Nov 8)", "The Profile in parts", "89"],
              ["5 (Nov 8–9)", "The one map, over our own tiles", "90–98"],
              ["6 (Nov 9–10)", "The Money, Neighborhood and History tabs; Discovery on the one map", "99–104"],
              ["7 (Nov 10–18)", "LiDAR heights and 3D; empty land; surface parking and land in use; built vs allowed (parked)", "105–112"],
              ["8 (Nov 12)", "The full chat page, the landing and the signed-in home", "113–117"],
              ["9 (Nov 12–16)", "Saved, question allowances, three sign-in providers, Settings, billing, Deep analysis", "119–124"],
              ["10 (Nov 14)", "The swap: the new UI the only UI, the old one deleted", "125"],
              ["11 (Nov 15–16)", "The folder renamed to src/app; About's dated notes; Privacy's sign-in lines; Deep analysis live", "126–127"],
              ["12 (Nov 18)", "Every open thread closed or parked", "131"],
              ["13 (Nov 18–19)", "The new-construction price, and selling a small building whole", "133"],
            ]}
          />

          <Sub>The look: SnowUI, Coastal, black for this lot</Sub>
          <P>
            Eleven Figma community kits were opened and compared against the wireframes&apos; five patterns (a side panel, a
            full-width tab bar, tiles with small charts, centered frosted cards, phone bottom sheets). The SnowUI dashboard kit won
            as the visual base: quiet neutral surfaces separated by fill rather than borders, tiles with one key figure, one
            highlighted bar among gray ones. It is drawings, not code, so every component was built in the repo&apos;s own React and
            Tailwind; three other kits each filled one job (phone sheets, the side panel&apos;s collapse, its light and dark check).
            Charts use the &ldquo;Coastal&rdquo; palette, validated for contrast in both themes. <Accent>This lot</Accent> is black
            in every chart and map (white in dark mode); &ldquo;you can click this&rdquo; is carried by the shape of controls,
            since SnowUI has no link color; status is always a word in a pill, never color alone. Where SnowUI&apos;s own values
            failed AA contrast (its 40% secondary text is 2.5:1 on white) the tokens are darker, and a test reads the stylesheet
            and checks every text pairing in both themes (Items 73&ndash;74, 76). An earlier warm palette of six earth tones was
            tried for the rewrite and rejected: it read as fall-themed.
          </P>

          <Sub>The pages</Sub>
          <WideTable
            headers={["Page", "What it is"]}
            rows={[
              ["Property Profile", "Six tabs over one map: Overview (one tile per tab, each with that tab's key figure and at most one warning), Build, Money (taxes, the Assessor's value by year, nearby sales with their search as chips, rent for this unit size, incentives), Neighborhood (walk, transit and bike scores, construction within half a mile, violent and property crime per 1,000 residents, top 311 requests, the tract beside its area but never race or ethnicity, assigned schools), History (one timeline of sales, transfers, permits, violations and appeals by year, and building facts from every source side by side when they differ) and Deep analysis. A sticky bar at the bottom of every tab looks up another address"],
              ["Ask drawer", "Chat about this lot, opened from the top bar and grounded on the assembled Profile; a term's Info popover can pre-fill a question, never send it"],
              ["Discovery", "The one map over the whole city colored by the chosen measure, six groups of plain-language filters, list cards with a colored slice of the block, search by address or PIN, the map's place kept in the URL"],
              ["Chat", "Named thinking steps, answers as plain text with citations as colored chips that show the cited passage on hover, and the evidence (sources and a map matched to the question) in a side panel"],
              ["Home and landing", "The landing for a visitor; for a signed-in user, a home with recent and saved lots"],
              ["Saved", "Lots with a private note and saved Discovery searches in the account, each saying what changed since it was saved"],
              ["Settings", "One section at a time: account, plan and questions, sign-in methods, preferences, your things, delete account"],
              ["Pricing", "Three equal plans under a centered heading; Coming soon while payments are dark"],
              ["Admin", "One section at a time, figures first, outstanding work as badges"],
            ]}
          />
          <P>
            Four page rules held across all of it, from the owner&apos;s reviews: Lucide icons only and no emoji; every number with
            its unit; links that leave the site open a new tab; and near-certain noise hidden by default behind an opt-in with a
            visible count. Blocks lay out by their own width through container queries, because a media query can&apos;t see the
            right-hand drawer squeezing them. Every route is checked for accessibility (axe) in light and dark, in Spanish at 360 px,
            and for horizontal overflow on five phones.
          </P>

          <Sub>The Profile in parts, and two ordering bugs</Sub>
          <P>
            The Profile arrives in parts (the first-screen story is under Engineering Challenges): every response is the whole
            Profile so far, and the page keeps the one with the highest version. Building the Money tab exposed that the version
            didn&apos;t mean what it said. A part snapshotted the record, then awaited the slow finishing steps, and only then took
            its version number, so a part that snapshotted before the incentives arrived could finish later and win. In two of
            three trials a lot inside a tax-credit tract read &ldquo;No&rdquo;. The snapshot and the version stamp are now one
            synchronous step, and a test that runs every part at once, with later calls finishing sooner, fails on the old code
            (Item 100). The same review found that after a server restart each part rebuilt the lost lookup on its own, starting
            again at version 1 against a page holding version 3, so the page threw every rebuilt answer away. A lost lookup is now
            rebuilt once, shared, with versions starting above the one the page holds, carried in its token (Item 101).
          </P>

          <Sub>Two languages</Sub>
          <P>
            Spanish is Mexican Spanish in the formal <em>usted</em> register everywhere, the owner&apos;s call in October: Mexican
            vocabulary rather than Spain&apos;s (<em>agregar</em>, not <em>añadir</em>; <em>terreno</em>, not <em>suelo</em>), the
            289 strings that had stayed English translated, and the report&apos;s catalog too. A test asserts that every
            English and Spanish catalog has the same keys and the same placeholders, the drift class behind an earlier &ldquo;3 of
            5&rdquo; bug. The chat model is told the dialect and the register, at no cost to the English path. A native speaker&apos;s
            read-through is still to come. Admin, About and Privacy are English only by design.
          </P>

          {/* ── Design System ── */}
          <SectionHeading id="design-system">Design System</SectionHeading>
          <SinceReplaced date="November 14, 2026">
            Bento Pro (the orange and violet look below) was replaced by the SnowUI frame and Coastal chart colors: black for
            the lot in question, no satellite map by default, the token mechanics kept (decision Items 74–77 and 125; see The
            Front-End Rewrite).
          </SinceReplaced>
          <P>
            As the surface area grew (Property Profile, Report, Discovery, chat, landing), arbitrary <Mono>text-[Npx]</Mono>{" "}
            sizes, ad-hoc <Mono>white/opacity</Mono> chrome, and off-palette hues had crept in. A unification pass
            replaced them with a small, role-based token system, and a later redesign ("Bento Pro") replaced its look while
            keeping its mechanics. The goal: decisions are made by <em>picking a token</em>, not inventing a value.
          </P>
          <Sub>Theming</Sub>
          <P>
            Every color is a CSS variable behind a stable Tailwind class name (<Mono>bg-nx-block</Mono>,{" "}
            <Mono>text-nx-ink</Mono>), so flipping between light, dark and system is a swap of the variables, not of the
            markup. A pre-paint script prevents a flash of the wrong theme (and the content-security policy carries its hash). An
            always-dark island, like the hero, mode-locks its subtree with a data attribute; content sections must flip.
          </P>
          <Sub>Palette: orange does the work, violet costs money</Sub>
          <P>
            A near-black canvas in dark mode and a warm near-white in light, separated by hairline borders rather than shadows.
            One brand accent, orange <Mono>#F9A474</Mono>, is the only chrome color in both modes; violet is reserved for anything
            that costs money (the report CTA, premium). Hue is otherwise reserved for genuine state (good, caution, bad) and for
            functional data encodings — map colors, the Discovery upside ramp, data pills — where color carries meaning rather
            than decoration. The chart rule is just as strict: series 1 is brand orange and series 2 a neutral gray, never
            blue — a validated-but-off-brand blue read as clip-art.
          </P>
          <Sub>Type scale</Sub>
          <P>
            Ten named steps replace every arbitrary pixel size — <Mono>text-display / stat / section / subtitle /
            lead / title / body / caption / micro / overline</Mono>. Each bakes in size, line-height, and weight, so
            you pick the step rather than overriding weight per use. Three scoped families: <Accent>Inter</Accent> for body and UI,{" "}
            <Accent>Inter Tight</Accent> for display headings only, and <Accent>JetBrains Mono</Accent> for PINs, code and data.
          </P>
          <Sub>Radius by role, and primitives</Sub>
          <P>
            Radius encodes role rather than taste: cards, panels and modals use the large bento radii (28px / 20px),
            controls and inputs <Mono>rounded-lg</Mono>, chips and badges <Mono>rounded-md</Mono>. Three shared primitives in{" "}
            <Mono>src/components/ui/</Mono> — <Mono>Card</Mono>, <Mono>Chip</Mono>, <Mono>Modal</Mono> — replace hand-rolled
            chrome, and the action hierarchy is fixed: one filled primary per row, outlined secondary, link-style tertiary, and a
            violet premium button.
          </P>

          {/* ── 20. Testing ── */}
          <SectionHeading id="testing">Testing</SectionHeading>
          <P>
            ~3,400 backend tests (about 3,340 unit + 62 real-API integration), plus 239 tests of the eval scorers themselves.
            The everyday baseline is <Mono>pytest -m "not integration"</Mono> — the integration tests hit live external APIs
            and fail on network/GIS flakiness, not code, and an autouse guard fails any unit test that touches the network.
            The frontend adds a <Mono>vitest</Mono> suite (809 tests across 88 files: the pure model behind each Profile tab and
            Deep analysis, the map style run through MapLibre&apos;s own style validator in both themes, the no-satellite default,
            Discovery&apos;s compiler, the correction form, i18n parity, token contrast in both themes, and a parser that fails on
            two sibling JSX elements with the same key), a Playwright suite over every route (axe in light and dark, Spanish at
            360 px, a keyboard walk, a stubbed shared link), an overflow audit across five phone profiles that can also run against
            production, and a <Mono>npm run build</Mono> (<Mono>tsc -b</Mono> plus Vite) that is the real deploy gate. The zoning-parity
            test diffs every hand-typed zoning standard against the ordinance tables parsed from the Municipal Code; the
            ordinance-pinned tests behind the Verifiable Answers section (transit benefits, coverage notes, provenance code
            sections) fail CI if a claim drifts from the code text.
          </P>
          <Table
            headers={["Domain", "Test Files", "Key Coverage"]}
            rows={[
              ["Core", "router, assembler, retrieval, synthesizer", "CA resolution, geocoding, intent classification, cap detection, permit aggregation"],
              ["Vector Search", "vector_search", "Payload conversion, section dedup, cross-ref expansion, legend detection"],
              ["Property", "parcels, characteristics, assessments, sales, tax_estimate, orchestrator", "GIS lookup + fallback, CCAO parsing, PIN resolution, tax calculation"],
              ["Regulatory", "overlays, flood, environmental, orchestrator", "22-layer ArcGIS parsing, FEMA zones, EPA brownfields, ARO housing"],
              ["Incentives", "tif, ez, oz, grant_programs, orchestrator", "TIF fund analysis, zone membership, OZ tract check, SBIF/NOF totals"],
              ["Neighborhood", "demographics, transit, walkscore, orchestrator", "Census tract resolution, CTA/Metra proximity, Walk Score parsing"],
              ["City Data", "socrata, zoning, food_inspections, vacant_buildings, aro_housing", "SoQL limit guard, ArcGIS parsing, inspection grouping, department counts"],
              ["Auth & Sharing", "auth, share", "OAuth flow, JWT token rotation, CSRF validation, share token CRUD"],
              ["Persistence", "db, conversation, models", "Schema migration, conversation CRUD, message saving, JSON blobs"],
              ["API & Integration", "api, integration, map_data, analytics", "SSE endpoint, end-to-end flow, row fetching, MoM trends"],
              ["Report & Payments", "report_tier0/1, report_render, zoning_extract, resolve_location", "Render isolation, zoning extraction, address→PIN precedence, Stripe entitlement"],
              ["Discovery", "discovery (compile/evaluate/registry) + vitest", "CQS compile, predicate evaluation, index build, FE compiler/selectors"],
              ["Legislation & code currency", "address_titles (352 recorded titles), rezonings, designations, applied_law, legislation_currency, ordinance_reader, clerk_client", "Title parsing with the unreadable ones pinned, \"never a count without a fresh check\", overlap rules, law applied ahead of codification pinned to transcribed ordinances, the 30-ordinance reader backtest"],
              ["Data health & confidence", "data_health_* (registry, probes, evaluate, store, alerting, contracts, sentinels, panel), confidence_state, provenance, partial_failures, since_then, report originals", "Status rules, alert transitions, F8 replay, boundary tests on every confidence threshold, a failure that raises and caches nothing, hash-checked report originals, a v14 database migrating in place"],
              ["Profile parts & timing", "profile_parts, timing, crime_cache, flood_artifact","The parts together equal the full response figure for figure; every part at once never stamps older data with a newer version; a lost lookup rebuilt once; the FEMA copy agrees with live FEMA"],
              ["Map tiles", "map_tiles, building_tiles", "The hand-written tile encoder against the format's worked example; a short source read refuses to build; merged tall outlines split"],
              ["Accounts & money", "quotas, identity, billing, payments, entitlements, deep_analysis, corrections","Eighty requests at once against a limit of fifty admit fifty; clarifications capped; no account linked by email; webhooks applied once and re-read from Stripe; a reviewed report never overrides a government record; no raw IP stored"],
              ["Discovery land rules", "discovery_lot_facts, discovery_rail_land, discovery_user_corrections, discovery_assessor_address","Rail, water, park, cemetery and road precedence; empty land; the Assessor's address shown only where it lands on the lot"],
            ]}
          />
          <P>
            Testing patterns: unit tests with <Mono>unittest.mock</Mono> for all I/O (Socrata, Qdrant, Census Geocoder,
            Cook County GIS, FEMA, EPA, CCAO). Shared fixtures in <Mono>conftest.py</Mono> (<Mono>mock_settings</Mono> with
            dataset IDs + limits). Async tests via <Mono>pytest-asyncio</Mono>. No external API calls — all network
            tests are mocked. Autouse fixture clears all 25 TTL caches between tests.
          </P>

          {/* ── Build Log ── */}
          <SectionHeading id="build-log">Build Log: October 2026</SectionHeading>
          <P>
            Twenty-eight queue items and two standalone fixes shipped between October 20 and 22, 2026 as one serial queue: each on its own branch, each a separate
            pull request with a decisions entry (what was decided, the alternatives, the evidence, when to revisit), each merged
            alone and verified against the live site before the next. The sections above describe what exists. This one is what was
            unexpected, because the plan was wrong or the world was, roughly in the order it was found.
          </P>
          <WideTable
            headers={["Expected", "Found", "What it changed"]}
            rows={[
              ["Backups were running", "The last one was a manual run on September 28; root's crontab was empty", "Restored, logged, alarmed on age, and copied off the box by a pull"],
              ["Only the plan's five demographic fields were stale", "The source dataset has 30 columns, so eight fields could never be filled", "Eight removed, so the model stops implying we hold a figure"],
              ["54 passed code amendments since the code's date", "97: a \"Signed\" status and subcategories the plan's rule dropped", "A different passed rule and a string-range category filter"],
              ["A dry run touches nothing", "It rewrote every section file and the vintage file", "A parse is no longer an ingest; vintages are collections behind an alias"],
              ["A tripped gate means a parser regression", "71 deleted sections were a real repeal", "Gates are read against the export's editor's notes, not overridden"],
              ["A \"March 18\" export is March 18 law", "Downloaded May 28; it already carried a May change", "Amendments are verified against section text, never the header date"],
              ["The City GIS accepts any client", "It answers 403 to a User-Agent that contains a URL", "The checker sends a plain User-Agent, with a comment saying why"],
              ["A cache of failures is harmless", "An Assessor outage read as \"no sales, no comps\" for up to a day", "Failures raise and cache nothing; four calls changed"],
              ["Flood failures are rare", "Three of four fresh FEMA lookups silently returned no zone; later 6 of 6 failed from the server", "A tri-state \"couldn't check\" on every surface; the retry rescued none in production"],
              ["Sentinels would catch misreads", "The first live run alarmed on 8 of 13 parcels, none real", "Resolved coordinates, an uncurated-overlay allowance, and a comparison that no longer string-matches"],
              ["Matching a rezoning by address is enough", "Production matched 6711 S Western Ave by address, not PIN, because the real path never set the PIN", "Identity is set from the reconciled parcel; a live check caught what hand-built tests could not"],
              ["\"Not yet on the map\" for landmarks is the same as for rezonings", "The landmark layers carry no ordinance number", "A different design: no name matching; the parcel's own overlay result decides"],
              ["Comparable sales yield 5–20 sales", "One to four; comps even differ between identical runs", "Most comps medians read a dash; the gate is a one-line decision left to the owner"],
              ["The kit passes after a small change", "It printed \"verdict text unavailable\"; a guarding test had begun skipping and was blamed on Node", "A skipped test in a PR is read, not explained away"],
              ["Local tests equal CI", "One PR failed in CI because a new file was untracked when the suite ran (some tests read the git index)", "Add new files, then run the final suite"],
              ["cp -n is a safe append", "On newer coreutils it exits non-zero for a skipped file, and the script ran under set -e", "rsync --ignore-existing; the second night's backup would have failed"],
              ["The vector store is closed to the internet", "(Earlier) the compose file published its port", "Closed; the push tool reaches it through an SSH tunnel to its bridge address, found without sudo"],
              ["Merge order doesn't matter", "(Earlier) three back-to-back merges collided at container recreation and took the site to a 521", "One merge, wait for its deploy, then the next"],
              ["An acknowledged source still pages", "An ack turns any alarm on that source into \"acked\"", "The amendment-review alarm is its own source, so the code text's ack cannot swallow it"],
              ["GitHub's job list shows a run's state", "Twice the run status and the job list disagreed, once for over an hour", "The live bundle and API are the evidence, not either list"],
            ]}
          />
          <P>
            Three rules governed all of it. <Accent>No production model tokens for build work</Accent>: verification used fixtures, recorded
            replays, direct reads of government APIs and, where a scanned ordinance needed reading, the engineer's own reading committed
            as a labelled transcription. A bare test run that touched the Anthropic API once was rejected for a low balance before
            anything was spent, and became a rule — run only the suite that excludes real-API tests. <Accent>Free tiers only, no new
            sign-ups</Accent>, which is why the alarms are Sentry email and scheduled workflows. And <Accent>a push to main is a
            deploy</Accent>, so every change is verified against what the live API and the served bundle say, not what git says.
          </P>
          <P>
            What is still honestly open, as of the end of the queue: the AI-read district is built and off, with its accuracy unmeasured
            on the production model; the chat answers under the new confidence rule have never been run end to end (that needs the
            production key); no purchase has gone through Stripe, so the original-and-updated-copy flow has run only against a seeded
            row; the monthly refresh guide has not been followed by a real refresh; vacant lots have no address point, so a rezoning on
            one is not flagged; and the comps gate and the tract-rate gate are product decisions waiting for the owner.
          </P>

          {/* ── Build Log: November ── */}
          <SectionHeading id="build-log-november">Build Log: November 2026</SectionHeading>
          <P>
            From October 25 to November 25, 2026 the work ran as workstreams (the parcel maps, rent, built vs allowed, the block
            rules) and then as the fourteen-phase front-end rewrite. The rules stayed the same: a decisions entry per change, the
            owner&apos;s go before anything reached <Mono>main</Mono>, no production model tokens for build work (chat was tested
            only when chat itself changed, and the one paid audit had a $1 budget), and every deploy checked against the live
            site. One rule was added: ready work is batched into one merge and one deploy. As in October, this table is what was
            unexpected; the bigger stories are under Engineering Challenges.
          </P>
          <WideTable
            headers={["Expected", "Found", "What it changed"]}
            rows={[
              ["A Clerk filing's stage can be read from its words", "\"3-Council Introduction\" read as a Council vote, on the real 1601 N Milwaukee response", "The stage comes from the Clerk's numbered state; anything else shows the Clerk's words with no tracker"],
              ["\"Something went wrong\" in chat was a bug", "Every failing turn was the model API refusing a spent credit balance", "Each step names itself when it fails, chat says when it is unavailable, and a billing or key failure pages through Sentry"],
              ["The monthly index rebuild finished", "It ran past systemd's 6-hour limit, and the reload sat in a step that never ran", "12 hours, a fixed container name so two builders can't run, and a reload only after a successful run"],
              ["The read-only backup key accepts rsync -r", "macOS's rsync sends --dirs, which the server's restricted rsync refuses; the tests' fake server accepted everything", "Each report PDF the newest database lists is fetched as one file, then hash-checked"],
              ["WeasyPrint 70 is a safe upgrade", "Identical text and page count, but the Contents page's dotted leaders misdrawn (2% of its pixels)", "Capped below 70, with a note that every other unpinned dependency can move the same way (it did: see below)"],
              ["A card mounts once", "The what-if card stacked 7–13 times on every Profile: two siblings shared one key, and each scroll re-render added one", "Distinct keys, and a test that parses every .tsx and fails on two sibling elements with the same key"],
              ["A flaky Discovery test was flaky", "A real race: a search could go out before the default sort", "Fixed in the code, not the test"],
              ["The County's LiDAR service answers our server", "It blocks the production server, as FEMA does", "The source copy is fetched on the Mac, installed on the server, and the tiles built offline there"],
              ["A blank square of the map was a missing tile", "Every tile answered 200; a fill pattern was added after the first tiles were cut, which then drew without it", "Patterns and pins are added before any tile is requested"],
              ["A zoom curve inside a per-kind match is a valid style", "MapLibre rejected the whole style, and the map went blank", "One zoom curve with the kinds inside each stop; the tests now run MapLibre's own style validator"],
              ["A rebuilt tile file reaches browsers", "Browsers kept a day-old cached tile, so a fix seemed not to work", "Tile URLs carry the file's version"],
              ["\"Within one story\" is a fair accuracy test", "Guessing 2 stories for every building in Chicago also scores 99.2%", "Exact stories is the measure, since one story off on a two-flat is a 50% floor-area error"],
              ["Census data can be fetched on demand", "The Census API began refusing keyless requests; Census Reporter serves only the newest release, and its PUMA answers come from the 1-year release", "Rent tables are built offline into committed files; a PUMA answer from any other release is an error"],
              ["A data-health alarm means stale data", "The street-centerline rule had crossed its alarm age before it was registered: it could never be green", "Frozen at its publish date, so it alarms only if the City ever changes it"],
              ["A tested dependency batch can be rebased", "The batch predated MapLibre: rebasing it would have put Mapbox and deck.gl back and dropped the crypto extra Apple and Microsoft sign-in need", "Reapplied by hand onto main"],
              ["An audit script logs its own model calls", "54 router calls went unlogged: the script ran without an open database", "Their cost estimated from the logged ones and stated as a range; the script opens the database first"],
              ["A crooked lot outline on localhost was a regression", "The review machine had lost its full-precision outline file, linked from a deleted worktree; production was fine", "Rebuilt locally; nothing changed in the code"],
              ["GitHub marks a stacked PR merged", "It can't when the PR's base was another branch, and a base change doesn't start CI (close and reopen does)", "Stacks are retargeted to main as one PR before the merge"],
              ["A revert fixes a deploy that broke", "The revert failed the same way: the cause was a dependency the rebuild picked up, not the change", "Read the container's log before reverting; production dependencies capped (see Engineering Challenges)"],
            ]}
          />
          <P>
            What is still open, as of November 28: the builder test never ran (no builders were lined up, and the owner waived it
            before the swap), so nothing in the new UI has been tested with a first-time user; 3D has not been timed on a real
            phone; built vs allowed is parked with 127 owner labels unscored; the chat audit&apos;s fixes wait for a model budget;
            payments are dark until production Stripe keys exist, so no subscription has been charged; Apple and Microsoft sign-in
            wait on their production settings; a native Spanish read-through hasn&apos;t happened; the measurement of user
            corrections waits for 50 accepted ones; surface parking from OpenStreetMap waits on a licence review; and the cleanup
            of what only the old UI used (1,453 unread translation keys, about 2,500 lines of frontend code and a stricter unused-code
            check in CI) is being re-landed after the outage below.
          </P>

          {/* ── 21. Design Decisions ── */}
          <SectionHeading id="challenges">Engineering Challenges</SectionHeading>
          <P>
            The hardest problems here were rarely algorithms. They were places where a correct-looking number was
            quietly wrong, or where every change was right on its own and the whole still got worse. Each entry: the
            problem, what we measured, what we chose, and what it cost. The full record of each is a numbered Item in
            the decision log.
          </P>

          <Sub>A 27-second page with no slow task</Sub>
          <P>
            A builder nearly closed the tab while a first Property Profile loaded. Timing every retrieval task inside
            the request (a collector that tasks inherit, so 36 parallel lookups report themselves) found no single
            culprit: a cold Profile made about 36 requests to the City and County data portals, and waiting for the
            slowest took 26.8 s at the median and 46 s at p95. The City portal answered a one-row query in 6 s at the
            median during the run, and the burst of our own requests doubled its times. A bigger connection pool
            would only have made the portal slower. What helped instead: a missing cache on TIF reports
            (repeat visits from 12 s to 0.5 s), six-hour caching of the daily crime figures, and a small first
            request that returns the lot, its district and what that district allows in about 2 s, by the same
            functions as the full response so no number changes when the rest arrives. Measuring production then
            showed a repeat visit still taking 4 s there: the federal flood map fails every request from our server
            while answering elsewhere, and a failure is never cached, so every visit asks again (Items 81–83).
          </P>

          <Sub>Splitting the page without a second version of the truth</Sub>
          <P>
            The next step was to send the Profile in parts: the overview first, the slow lookups (crime, 311, grants,
            neighborhood) after it. The risk was two sources of truth: several figures read many parts at once (how
            many units the lot allows reads the zoning, the lot, a special district and a rule about the rest of the
            block), so a part computing its own figures could show a number that changes or disagrees. Instead each
            lookup keeps one record on the server; every part writes its raw results into it, and every response is
            the whole Profile so far, assembled by the same functions as the full response. Tests check that the parts
            together equal the full response, figure for figure. Measuring found three things to undo. The overview's
            slow tail was two City lookups for building records on commercial lots (up to 23 s), so they moved to a
            late part. The 20 s per-source deadline started counting while a source waited in our own queue, so
            queued sources gave up early. And capping the late lookups at 4 at a time halved the parallelism the old
            page had, taking the whole page to 41 s; the cap went back to 8. The overview now answers in about 4 s at
            the median on a first visit (Item 89).
          </P>

          <Sub>A federal map that refused our server</Sub>
          <P>
            Every Property Profile on the live site said the flood zone couldn't be checked. From a home connection
            FEMA's flood map answered the same query in about a second. From our server, which sits in Germany, it
            accepted the connection and then cut it off during the secure handshake, ten times out of ten, on both of its
            addresses, while fema.gov itself answered 403. No retry or client setting gets past a block on where the
            caller is. Flood zones change only when FEMA revises a map, so the polygons covering Chicago now ship with
            the app: FEMA's own layer, fetched tile by tile from a machine it answers, clipped to the city, and
            matched by point-in-polygon in about 22 microseconds. The build refuses to write a copy that covers less
            than 98% of the city, a guard that caught its own first run (it de-duplicated on an ID that isn't
            unique and kept 3 polygons). The copy agreed with live FEMA at 400 of 400 test points. The cost is
            vintage: a map revision FEMA issues later won't show until the next rebuild, so data health warns at
            200 days and alarms at 400, and the blocked live check now only warns while the copy is fresh. Verifying
            the fix also showed the per-request timing lines had never reached the production logs (the app set no log
            level, so Python dropped every info line); with that fixed, a repeat Profile takes about 50 ms on the
            server (Items 84–86).
          </P>

          <Sub>A map drawn from the City's own records, a meter at a time</Sub>
          <P>
            The new map had to look like a city-builder game's map: dim land, meaningful fills, streets as clean gaps.
            A stock map style can only hide layers, so the map is now our own: MapLibre over tiles cut from government
            data with the same hand-written tile encoder Discovery uses. The base is the City's 54,557 street
            centerline segments with their own road classes, plus parks, water and the city boundary; a close-in view
            downloads about 15 KB of it, where Mapbox's stock base cost about 440 KB. Zoning is the City's 15,043
            districts. Simplifying them as one shared-edge surface (the fix for the slivers of the old map) was refused
            outright: the City's layer is not a valid coverage, so its output couldn't be trusted, and zoning ships
            unsimplified instead. A check reads the district of 510 lots, 400 of them straddling a district line,
            from the source and from the tiles at four zooms: no differences. Two errors only an eye caught: the
            County's tax-system parcel outlines are rounded to about a meter, so straight lot edges stepped (the
            County's own 2021 layer at full precision now draws 98.3% of lots, where it still matches today's lot),
            and zoning sat about half a meter west and a meter north of every lot line, because the City's service
            applies a datum shift when asked for GPS coordinates that no other layer has. Asked in the datum its data
            is stored in, zoning lands on the lot lines (median gap 0.00 m) (Items 90–93).
          </P>

          <Sub>A page that grew one honest sentence at a time</Sub>
          <P>
            Every workstream added a correct caveat, date or method note to the Property Profile, and each passed
            review on its own. Measured as a whole, the page had reached about 3,000 words at equal weight, and the
            opened "What you can build" section alone printed 1,085 words with 10–13 dates and 19–26 record numbers.
            Per-PR review can't see a page, so the page got an owner: a Playwright budget on four reference parcels
            that counts first-screen words, amber items and solid-orange buttons, and may only ratchet down. Evidence
            moved one click away behind a fixed set of icons. Result: the opened section went from 1,085 to 291
            words with nothing deleted. Cost: a test that fails on a live source outage unless it allows a few words
            for honest "not checked" rows (Items 49–55).
          </P>

          <Sub>One outline drawn for a whole development</Sub>
          <P>
            A $1 parcel showed a 143,032 sq ft lot. The County draws one outline for a divided development (the
            townhouses, the common area, the condo buildings) and puts it on every member PIN, so each one's "lot"
            is the development's. 3,399 base parcels in 973 groups share an outline, the largest group 372. Splitting
            the area among them would invent a lot size no record gives, so the area is withheld with its reason, and
            everything computed from it goes with it. The check had to be cheap on the request path: the members sit
            on one block, so a primary-key range over the block's PINs finds them in about a millisecond (Items 46,
            59).
          </P>

          <Sub>A field that was silently empty in every build</Sub>
          <P>
            The Discovery index has always had a "units" field, and it was empty for all 747,530 residential parcels.
            The Assessor writes the apartment count as a word ("Two" to "Six"), and an integer parse turned every
            one into nothing without an error. It surfaced only when a block-face test needed it and a measurement
            found the source 99% filled. The fix is a decoder; the lesson is to measure how full each field is after
            a build, not just whether the build passed (Item 59).
          </P>

          <Sub>A building that belonged to three lots</Sub>
          <P>
            The Profile said 1601 N Milwaukee was built to about 1.3 of an allowed 2.2 floor-area ratio, while the
            new capacity map refused to color the same parcel. Both read the same Assessor record: a commercial
            building recorded across three base parcels. The verdict divided the whole building by the keypin's one
            lot. We took the map's stricter rule: a building spanning several lots gives none of them its total, and
            the verdict says the existing floor area is unknown. Two surfaces of one page should never disagree
            (Items 40, 61).
          </P>

          <Sub>Hiding noise without hiding anything silently</Sub>
          <P>
            Discovery's largest "vacant lots" were 100,000+ sq ft strips, and 86% had no street address of their own:
            rail, utility and common land. The first idea, hiding every parcel without its own address, would have
            hidden 25% of the city (218,608 parcels, most of them ordinary lots). Scoped by measurement, the default
            hides vacant land over an acre with no address of its own (464 parcels citywide) and vacant common land on
            a development's shared outline. A first version also hid every parcel on a shared outline; the rebuilt
            index showed that was 11,254 condo units in six neighborhoods alone, so buildings were taken out of the
            rule. The rule lives in the
            canonical query, not as a post-filter, so the evaluator, the sentence and the count all see it, and the
            page always says how many were hidden with a one-click "Show" (Items 58, 60).
          </P>

          <Sub>Is rent really up, or is that survey noise?</Sub>
          <P>
            Comparing rents over time from the Census survey has three traps: overlapping 5-year periods share years,
            the two periods use different tract boundaries (2010 and 2020), and every median carries a margin of error.
            The trend compares two non-overlapping periods, each summed from its own vintage's tracts, applies the
            Census test for a significant difference, and adjusts for Chicago inflation. Result: 40 of 77 community
            areas show "not a clear change", which is the honest answer rather than a number to over-read (Item 62).
          </P>

          <Sub>A reranker that hung the paid report</Sub>
          <P>
            The $25 report timed out because five parallel searches each ran a CPU cross-encoder on a 4-vCPU box. A
            concurrency and batch fix cut the native time from 35.7 s to 12.4 s, but one 20-pair pass still took about
            40 s on the production CPUs. Instead of tuning further, the report stopped needing the reranker: zoning
            standards are extracted once, offline, from the complete code sections, with the ordinance's own table
            authoritative over the model's reading. 57 of 59 districts read at high confidence with zero FAR errors.
          </P>

          <Sub>Testing a hover in a browser with no hover</Sub>
          <P>
            The Discovery dot preview worked by hand and failed in automation. Headless Chromium reports a coarse
            pointer, and the first version skipped hover previews on coarse pointers, so the test never saw one. A tap
            sends a move and then a click anyway, so hover is no longer gated on the pointer type, and the budget test
            now finds a dot by sweeping real pointer moves across the map (Item 57).
          </P>

          <Sub>A source that went blank without failing</Sub>
          <P>
            The City republished its Enterprise Zone dataset as a map view, and the old address kept answering: six
            features, every geometry null, no columns. Nothing errored, so the loader built zero zones and every
            parcel read "not in an Enterprise Zone", and the citywide Discovery index marked all 882,328 parcels
            outside one. The data had moved to the map's backing dataset, found through the catalog's own link. The
            lasting fix is the rule: a source that returns nothing usable now fails like any outage, so the page says
            "Not checked" instead of "no", and Discovery leaves the field empty rather than false (Item 64).
          </P>

          <Sub>An error that came back as a success</Sub>
          <P>
            After the Enterprise Zone fix, a sweep of the retrieval layer's 70 catch-all error handlers looked for the
            same shape: a failure returned as the value a real "no" returns. Fifteen did. The worst was HUD's
            Opportunity Zone, tax-credit tract and New Markets layers, which answer a failed query with HTTP 200 and an
            error body; read as "no features", that cached "not designated" for a day. Others: a bad Walk Score key
            cached for two days, a parcel lookup that remembered an outage as "no parcel here", and a brownfield search
            the report listed as done when it hadn't answered. The same pass found Opportunity Zones matched by 2020
            tract numbers against 2010 designations, so it now asks by the parcel's point. Every one now raises, caches
            nothing, and the page names what it couldn't check (Item 65).
          </P>

          <Sub>Reading "block face" the way the code does</Sub>
          <P>
            An RS-3 lot can hold a two-flat when 60% of the lots on its block face already have two or more units. A
            first measurement approximated the block face as a hundred-block of one street and counted only RS-3 lots.
            The code says otherwise: every zoning lot on that side of the street, between the two nearest intersecting
            streets. The City's street centerlines record which street each segment meets at each end, so the face is
            built by walking segments until both ends meet a real street, and every lot on it counts whatever its
            zoning. The result feeds the same unit count the Profile, the report and chat read, and a face we can't
            judge says so instead of saying no (Items 44, 67).
          </P>

          <Sub>Six hundred thousand lot outlines without a tile server</Sub>
          <P>
            Discovery's map drew matches as dots because shapes for every lot in the city seemed to need a tile
            toolchain, a hosting decision and a new map library. A prototype showed none of that was needed: the
            vector-tile format is small enough to encode by hand (about 120 lines, tested against the format's own
            worked example), Mapbox already draws such tiles natively, and the whole city is 604,220 outlines in 26.5
            MB, built in about three minutes after each monthly index rebuild and served from one file. The tiles carry
            only shape and PIN; which lots a search matched is set per PIN in the browser, so one tile set serves every
            query. The County's own outlines had 806 broken rings that stopped the first citywide run; they are
            repaired or counted, never fatal (Item 68).
          </P>

          <Sub>Finding empty land when the tax roll and the address both mislead</Sub>
          <P>
            A builder looking for an empty lot had no good way to find one. Discovery called a lot vacant from the
            Assessor's tax class, and gave a lot with no address of its own the nearest address on record, marked
            approximate. That address was always a neighbor's: labeling lots, the owner was led to the house next door.
            The Assessor keeps its own address for every PIN, but it includes placeholders, so it is shown only where it
            lands on the lot: the City's street centerlines must put the number on that side of that block, within six
            numbers of where the lot sits. On 2,000 lots with known addresses the check kept 96.4% of the real ones and
            let through 0.25% of addresses five lots away. It cannot tell next-door lots apart, so the Profile is
            opened by PIN and never searches records by that address. For &ldquo;empty&rdquo;, two independent building
            sources are checked against every lot outline: the City's footprints and the County's 2022 LiDAR. They agree
            on 92.4% of lots. Where they disagree, demolition permits settle most cases: 74.5% of vacant-class lots
            whose City footprint survives with nothing in the LiDAR have a demolition permit, against 7.6% of houses.
            The tax class alone missed about 10,000 City-owned and 12,000 parking lots, and 15% of vacant-class lots
            weren't empty. A blind check by the owner, in Street View, found 43 of 43 empty on vacant, City-owned,
            parking and exempt land, but only 6 of 13 on lots taxed as houses or shops, so only those four kinds are
            offered. The LiDAR is measured against every lot once into a small table, so the monthly build never loads
            1.25 million outlines (Items 109–110).
          </P>

          <Sub>Parking lots, and the empty land that was really road</Sub>
          <P>
            The owner asked where the surface parking lots are. Three sources each claim to know: the Assessor's class
            (its minor-improvement classes are mostly paved lots), the regional planning agency's 2023 land-use
            inventory, and OpenStreetMap. Matched against every lot outline, they disagree in instructive ways. The
            planning inventory codes a lot that serves the business next door to that business, so it calls only 600
            lots parking; OpenStreetMap had drawn barely a third of the Assessor's lots. A blind check by the owner in
            Street View settled it: the Assessor's class with nothing standing on the lot (the footprint and LiDAR test
            built for empty land) was parking 23 times out of 23, while the inventory alone was right 4 times out of 6
            and OpenStreetMap waits for a licence review. The same inventory exposed a problem in the empty-land filter
            itself: about one empty lot in five was road right-of-way, rail or park. Two blind draws found 27 of 27 of
            the road lots really were road or rail, so 6,563 of them are now hidden by default, with a visible count,
            and the parks stay (only 2 of 6 checked were parks). The map gained a land-in-use mode in which parking
            carries small P marks, so it never depends on color alone (Item 112).
          </P>

          <Sub>Showing which sentence of the code an answer stands on</Sub>
          <P>
            A chat answer cites code sections by number, and the new evidence panel opens each one on the passage the
            answer used. Asking the model to name its passage would cost tokens on every answer and change a prompt
            that wasn&apos;t otherwise changing, so the panel finds it instead: every sentence of the answer that cites
            the section is matched against the section&apos;s sentences, with shared numbers and district names weighing
            three times a word. The owner then opened an older answer and found nothing highlighted. Two habits of the
            text were to blame: the answer writes &ldquo;RS-3&rdquo; where the ordinance writes &ldquo;RS3&rdquo;, and
            &ldquo;reduction&rdquo; where it writes &ldquo;reduced&rdquo;. Joining district names and comparing words by
            their first five letters fixed both; a sentence must still score four points or nothing is lit, so a weak
            guess never passes for a quote. Both interfaces now share one chat lifecycle (loading, saving, the doors in
            from other pages) instead of a copy per interface (Items 113&ndash;117).
          </P>

          <Sub>Counting questions so a deploy can&apos;t forget them</Sub>
          <P>
            Chat limits used to live in the server&apos;s memory, so every merge, which deploys, gave everyone a fresh
            day, and a separate cap of ten questions per conversation sat on top. The allowance now lives in SQLite: three
            questions in total for a signed-out visitor, fifty a month on a free account, two hundred on Pro. The
            interesting part was the shared database connection. The obvious design, a transaction per question, breaks
            when two requests open transactions on the one connection the app shares, so each counter is a single
            statement that adds one only while it is under the limit; eighty requests at once against a limit of fifty
            admit exactly fifty. Building the spend cap turned up a leak: the call that translates a clarifying question
            for Spanish speakers was logged under a phase name the table&apos;s own check rejected, so that spend never
            reached the cap. The table was rebuilt without the check and every model call now records whose question it
            was (Item 120).
          </P>

          <Sub>Saved lots that say what changed</Sub>
          <P>
            Saving a lot is easy; telling someone what changed since is the useful part. A saved lot reports the sales,
            City permits, violations and rezoning filings dated after the day it was saved, and its zoning, overlays and
            passed ordinances against a baseline the server records on the first check, never from the browser. A failed
            lookup says it couldn&apos;t check rather than &ldquo;nothing new&rdquo;. One rule came from the owner&apos;s
            review: a lot whose only address belongs to a neighbor is never looked up by that address, since the records
            would be the neighbor&apos;s, and the card says why (Item 119).
          </P>

          <Sub>Three ways to sign in, and why an email address links nothing</Sub>
          <P>
            Adding Apple and Microsoft beside Google looked like two more buttons. Reading the existing code first turned
            up a crash waiting to happen: the users table required every email to be unique, so the first person to sign
            in with Microsoft using the same address as their Google account would have hit a database error. The tempting
            fix, joining the two accounts because the emails match, is a known way to take over accounts: a Microsoft
            account&apos;s email is whatever its company administrator typed, never proof of ownership, and Apple often
            hides the real address. So an account is now reached only by the provider and that provider&apos;s own id for
            the person; a second sign-in method is added deliberately from Settings, and refused when it already opens
            someone else&apos;s account. Each sign-in carries a one-time state tied to the browser, a nonce and, where the
            provider allows it, PKCE, and the provider&apos;s signed ID token is checked against its published keys. Apple
            answers with a cross-site form post that ordinary cookies don&apos;t ride, so its state travels in a cookie of
            its own. Deleting an account no longer resets the month&apos;s questions, and a localhost-only test sign-in lets
            every signed-in screen be reviewed without real accounts (Item 121).
          </P>

          <Sub>Taking money without trusting the order Stripe tells you things</Sub>
          <P>
            The subscription code already existed and looked finished, but reading it before adding a yearly price
            turned up three ways it could go wrong with real customers. Stripe&apos;s notifications updated the account&apos;s
            role directly, so an administrator who subscribed would have been demoted to an ordinary account the day the
            subscription ended. Notifications were applied in the order they arrived, which Stripe does not promise, so a
            late &quot;active&quot; after a cancellation could have handed out Pro forever. And nothing stopped a person with two
            tabs open from paying twice. Now the plan is worked out when it is read, from the subscription&apos;s state and
            never written into the role; every notification must carry Stripe&apos;s signature, is recorded once by its id,
            and is answered by asking Stripe for the subscription&apos;s current state instead of believing the message; and
            an account gets one Stripe customer, an open checkout is reused, and a second subscription that still slips
            through is cancelled and refunded. Returning from the payment page proves nothing, so the page waits for
            Stripe&apos;s own word. It all ships switched off until production keys exist, and the server refuses to start
            with a live key anywhere but production (Item 123).
          </P>

          <Sub>Deleting the old UI in the same move as the switch</Sub>
          <P>
            The rewrite ran for a week behind a preview flag, page by page, beside the live site. The owner chose a
            one-way switch: no fallback flag and no period with both, because two UIs meant every fix twice and a
            reason to never finish. Before any code, an audit listed everything the old UI did that the new one
            didn&apos;t, and each item got a build, redirect or drop decision. It found a real gap (the new chat page
            couldn&apos;t delete a conversation) and one false alarm (share and export were already there). Then the
            flag, the badge, the preview tag and the per-route switch came out, and a reachability pass from the new
            entry point marked everything nothing imported: 149 files, their tests, the Mapbox and deck.gl
            dependencies and seven backend routes only the old pages called, about 32,000 lines. The new pages
            (this one included) were restyled into the new frame rather than redesigned, and every URL was kept
            (Item 125). The sweep run right after the deploy found two bugs no local check could: production&apos;s
            nginx served the map&apos;s module worker (<Mono>.mjs</Mono>, a type its MIME table lacks) as a binary
            file, so the browser refused it and no map drew, and a page load of <Mono>/chat</Mono> went to the
            backend&apos;s POST-only chat endpoint. The dev server handles both itself, so they surfaced only behind
            the real server; both were fixed within the hour, checked in an nginx container first.
          </P>

          <Sub>Heights from LiDAR that were worse than the records they would replace</Sub>
          <P>
            Discovery had 8,192 lots whose City footprints carry no story count, so no floor area and no room to build. The
            County&apos;s 2022 LiDAR footprints looked like the answer: 779,930 buildings in Chicago, each with a measured height.
            Matching them to the City&apos;s footprints and fitting stories from height on half the buildings, then testing on the
            other half, gave 79.9% exact. Two checks stopped it. First, &ldquo;within one story&rdquo; scored 99.2%, but so does
            guessing two stories for every building in the city, so only exact counts mean anything. Second, against an
            independent source (the Assessor&apos;s building area) the floor area from LiDAR stories was within 25% on 48.8% of lots,
            worse than the City&apos;s stories already in use (53.2%), and worst on apartments and shops, where rooftop equipment
            and towers on podiums raise the highest point. The lots that needed filling skewed to exactly those, and to sheds
            under the LiDAR&apos;s 7 ft minimum. So the fill was a no-go and the lots stay unknown; the heights went to the one use
            they suit, 3D, in feet and never as stories (Item 105). A better measure needs the raw point cloud, about 140 GB, whose
            download host answers scripts with a bot check we don&apos;t get around.
          </P>

          <Sub>The Willis Tower as one block, and a one-story shop sixteen stories tall</Sub>
          <P>
            The County records one height per outline, the highest point inside it, so 3D draws each building as one prism: the
            Willis Tower is a single 120,366 sq ft block raised to its antennas&apos; 1,727 ft. That is said on the map rather than
            hidden. Worse was the owner&apos;s first look, a one-story building beside a tower on Diversey drawn eleven stories
            high: one County outline had merged a 16-story tower with three low City footprints, and all four rose to 173 ft.
            Measured citywide, 17,918 outlines merge 49,336 footprints, mostly row houses of one height (harmless), but 852 tall
            outlines hold a low or unstoried footprint. They are now split along the City&apos;s footprints, each piece keeping a
            height only where something measures it, and a piece with no measure drawn low and see-through. The owner&apos;s second
            look found the lot he&apos;d clicked still tall: a one-story shop covered by the tower&apos;s own 2015 City footprint,
            which no split along footprints could see. So tall pieces are also cut along lots the Assessor classes as one-story,
            drawn at 22 ft, a rule checked before use (only 127 of 317,508 measured buildings on such lots reach 60 ft). Two
            buildings under one 112 ft outline on Diversey and Clark stay wrong, because no record gives either its own height,
            and the decision log says so (Item 106).
          </P>

          <Sub>A minor version that took the site down for an hour</Sub>
          <P>
            On November 25 a deploy of the post-rewrite cleanup failed its health check, and the site served Cloudflare&apos;s 521
            for about an hour. The obvious move, reverting the cleanup, failed the same way, which was the useful part: the cause
            wasn&apos;t the change. The container&apos;s log named it. The rebuild had picked up the new major version, sentry-sdk
            3.0, which rejects an option our start-up passes, so the backend raised at import and restarted in a loop, and the
            frontend never started behind it. Nothing had caught it because Sentry starts only when a DSN is set, which is
            production alone; local runs, CI and the image check never execute that line. The fix caps sentry-sdk below 3, checked
            by building the image and importing the app with a DSN set (Item 138). It was a failure the record had predicted: when
            WeasyPrint 70 was capped in October, the note said every other unpinned production dependency could move the same way
            on any cache bust. The remaining fix is a lock file, so a rebuild installs what was tested; and the cleanup itself is
            being re-landed on its own, since it was never the problem.
          </P>

          <SectionHeading id="decisions">Design Decisions</SectionHeading>
          <WideTable
            headers={["Decision", "Alternatives Considered", "Why This Choice", "Tradeoff"]}
            rows={[
              ["SSE streaming", "WebSocket, polling", "Unidirectional server→client fits synthesis streaming; no bidirectional state needed", "Harder to debug than polling; connection management"],
              ["SQLite (aiosqlite)", "PostgreSQL, localStorage", "Single user, single writer — simplest correct solution; WAL mode for concurrent reads", "Not multi-writer safe; migration needed at scale"],
              ["Custom SVG charts", "recharts, chart.js, visx", "Existing PieChart was already custom SVG; avoids 200KB+ dependency; exact theme match", "More code to maintain; no pre-built chart types"],
              ["bge-base-en-v1.5", "OpenAI text-embedding-3, Cohere", "Local (no API calls), free, same BGE family as reranker, 768-dim for legal text discrimination", "Slower cold start (~8s), CPU-bound encoding"],
              ["Census Geocoder", "Google Maps, Mapbox Geocoding", "Free, no API key, deterministic, no rate limit concerns", "Less accurate than Google for ambiguous addresses"],
              ["Qdrant (self-hosted)", "Pinecone, Weaviate, ChromaDB", "Free, Docker-based, payload filtering for cross-refs, HTTP API avoids client version conflicts", "Self-hosted = operational burden; no managed scaling"],
              ["Rerank before dedup", "Dedup then rerank", "Best chunk per section survives after blending; multi-part sections get correct chunk selected", "Slower (reranker runs on all ~60 candidates)"],
              ["Per-message context", "Shared conversation context", "Citations survive across turns; per-question state switching; map data staleness tracking", "Larger SQLite blobs; more storage per message"],
              ["Map data in SSE", "Separate /api/map-data call", "Eliminates round-trip for current turn; keeps client state in sync", "Larger SSE payloads; coupling between chat + map flows"],
              ["Analytics as text", "JSON in synthesis prompt", "~40% token savings; trends read naturally in synthesized answer", "Less structured; harder for Claude to parse edge cases"],
              ["Deck.gl + Mapbox", "Leaflet, Google Maps", "WebGL handles 1000s of points; declarative layer API; dark basemap", "Heavier bundle; Mapbox token required (public pk.*)"],
              ["10-message limit", "Unlimited, sliding window", "Controls token costs; prevents context window explosion", "Users must start new conversations; no long sessions"],
              ["Hardcoded CA aliases", "API lookup, LLM resolution", "Fast, deterministic, no network call; aliases are stable", "Can't add aliases without code change"],
              ["JSON blob columns", "Normalized tables", "Context/plan/mapData written once, read whole; no query benefit from normalization", "Can't query individual fields within blobs"],
              ["Non-fatal LLM logging", "Required logging, separate service", "DB errors in tracked_create/tracked_stream are caught — logging never degrades chat UX", "Silent logging failures; could miss cost data"],
              ["Google OAuth", "Email/password, magic link, Auth0", "One-click sign-in, no password management, no email service needed, trusted provider", "Google-only; users without Google accounts can't sign in"],
              ["JWT + httpOnly cookies", "Session storage, bearer tokens in localStorage", "XSS-proof token storage; browser auto-sends cookies; no JS access to tokens", "CSRF protection needed (double-submit pattern); cookie config complexity"],
              ["In-memory rate limiting", "Redis, database-backed", "Single-process — in-memory state is correct and simplest; no external dependency", "Resets on restart; not horizontally scalable"],
              ["Domain orchestrators", "Monolithic retrieval function", "Each domain has different data sources, access patterns, and fallback strategies; separation of concerns", "More modules to maintain; orchestrator coordination overhead"],
              ["Hetzner (CX22, now CX32)", "AWS EC2, DigitalOcean, Railway", "Started at 4GB RAM for €4.50/mo — 5-10x cheaper than US cloud for equivalent specs; bumped to 8GB when the discovery index and PDF rendering landed", "Higher latency for US users (~100ms); no managed scaling"],
              ["Cloudflare Origin Cert", "Let's Encrypt + certbot", "15-year validity, zero renewal automation, no cron jobs, no renewal failures", "Locked into Cloudflare proxying; cert only valid behind Cloudflare"],
              ["Concurrency semaphore", "Unbounded parallelism, queue", "Prevents OOM from 10+ concurrent retrieval tasks on 4GB RAM; simple asyncio primitive", "Limits throughput; sequential bottleneck under high concurrency"],
              ["ML preload at startup", "Lazy-load on first request", "First user doesn't wait 8s for model download; OOM caught at deploy time, not at runtime", "Slower container startup (~30s); startup fails if model missing"],
              ["CPU-only PyTorch", "Full PyTorch with CUDA", "Production server is x86 CPU; avoids shipping ~2GB of unused CUDA libraries", "No GPU acceleration; inference is slower (acceptable for query volume)"],
              ["Conversation sharing via token", "Snapshot duplication, public URLs", "No data duplication; CASCADE delete auto-revokes; owner retains control", "Share breaks if conversation is deleted; no offline/archived shares"],
              ["Property Profile as free zero-LLM hook", "Gate everything behind chat/auth", "Fast, zero-cost facts earn trust before asking for an account or payment; pushes users to Property Profile first, chat second", "Some users never reach the paid report"],
              ["$25 per-unit report wedge", "Subscription-only", "A $25 per-parcel decision is a far lower bar than $99/mo; a tangible PDF that markets itself", "Lower ARPU than pure subscription; per-report compute cost"],
              ["Precomputed zoning cache", "On-demand reranked AI extraction", "Reranker too slow on prod vCPUs; deterministic full-section fetch + hybrid merge is faster AND more accurate (57/59 high-confidence)", "Cache must be rebuilt when Title 17 changes; setbacks uncross-validated"],
              ["SelectedParcel single write site", "Resolve the parcel ad hoc per surface", "Guarantees the pin shown is the pin queried, purchased, and reported on", "More plumbing; every handoff must thread identity"],
              ["Address→PIN via Address Points", "Census geocode + nearest centroid", "Authoritative resolution to the exact parcel — typed addresses were ~77% wrong while GIS is down", "One more Socrata dataset; coverage gaps degrade to 'approximate'"],
              ["Stripe hosted Checkout", "Self-hosted card form", "No PCI surface; one integration covers both one-time and subscription", "Redirect flow; Stripe lock-in"],
              ["Off-box, memory-bounded index build", "Build on the live serving process", "Full-city index build (~3GB) doesn't compete with the server for RAM; bounded by per-CA ingest + streaming finalize", "Extra deploy step; index is stale between monthly rebuilds"],
              ["Subprocess PDF render", "Render in the request process", "Isolates WeasyPrint memory — an OOM kills the child, not the worker", "IPC + temp-file handoff overhead"],
              ["Role-based design tokens", "Ad-hoc Tailwind classes", "Picking a type/neutral/radius token prevents drift across a growing surface area", "One-time migration cost"],
              ["Benchmark key from primary sources, failures published", "A benchmark scored against the product's own output; publishing only the passing runs", "A key read from the ordinance, with the failing first run kept, is the only way a score can mean something; each fix then ships with a before/after row", "Twelve parcels show kinds of failure, not a rate; the key still needs outside review"],
              ["One deterministic helper per claim, pinned to the code text", "A prompt rule; trusting the model's memory of the ordinance", "The Profile, a cold chat turn and the handoff all read the same answer, and a wrong claim fails CI", "Each claim needs a helper and a test; coverage grows one claim at a time"],
              ["The model never writes URLs", "Trusting citations; post-hoc link checking", "A streaming guard drops any link we didn't supply and a footer is built from provenance, so a reader can't land on a page that doesn't say what the answer claims", "Conservative: a real City page the model wrote is dropped unless we supplied it"],
              ["Say where the analysis stops", "Presenting the page as a determination", "A screening page that never states its edges reads as an official answer; the City's Zoning Verification Letter is named as the confirmation", "More text on the zoning card; notes must be kept pinned to the code"],
              ["Fail-closed production config", "Convenient dev defaults in every environment", "Missing auth, a published JWT key or unsigned webhooks are vulnerabilities, not conveniences", "The app refuses to start until production settings are right"],
              ["CodeQL + Dependabot, not an LLM reviewer", "A model reviewing every PR", "The model reviewer never ran (no key) and a permanently red check is worse than none; the free native tools are real and gate nothing falsely", "Security only — no general correctness reviewer"],
              ["Truncation notice before a higher token cap", "Raising the output limit", "Shorter answers plus a visible cut-off notice fixed the silent failure without raising per-answer cost", "Two of seven benchmark answers still reach the cap (and say so)"],
              ["Explained absence over a fuller-looking metric", "Attributing a multi-parcel complex's area to one lot", "A wrong 745,629 sq ft on a single lot is worse than an honest blank with a note; the coverage number dropped on purpose", "Lower headline coverage"],
              ["Batch dependency PRs", "Merging each Dependabot PR", "Every merge to main is a deploy; ten merges is ten rebuilds and ten outage windows", "One larger change to review"],
              ["The backend decides confidence; everyone else prints it", "Each surface recomputing its own thresholds", "One function holds every rule, boundary-tested on both sides, so the Profile, chat and report cannot disagree about a figure", "Frontend and report mirror the quiet-by-default caption rule and must be kept in step by tests"],
              ["Withhold a figure by removing it from the model's context", "Prompting the model not to state it", "A model that has seen \"poverty 1.0%\" can still say it", "Chat says less on small tracts (6% of sampled tract figures)"],
              ["A failed lookup raises and caches nothing", "Returning an empty result and caching it", "An outage read as \"no sales\" or \"no flood zone\" for hours; an exception cannot be mistaken for a value", "Pages show \"couldn't check\" when a service fails, which production's FEMA lookup does often"],
              ["A source registry that reads each source's own newest date", "Alerting on request errors alone", "A stalled feed or a renamed column is a wrong answer long before it is an error", "82 entries to keep honest; thresholds are defaults until they meet real traffic"],
              ["Pull-based off-box backups", "Pushing to cloud storage", "The server holds no credential for the copies, so a compromised server cannot delete them", "Copies go stale if the owner's Mac is off"],
              ["Apply passed law ahead of codification, labelled", "Waiting for the publisher's next export", "Council's changes reach users in days, not ten weeks, and the page says it is ahead of the text", "Each rule is transcribed from a scanned ordinance and pinned by a test until a refresh carries it"],
              ["Show a model-read district only when the live map agrees on the from-district", "Trusting the model's JSON", "A deterministic check is the only thing that catches a misread", "Shown for fewer ordinances; the feature ships off until its first approved run"],
              ["Keep the first render of a purchased report as its original", "Re-rendering on every download; back-filling old purchases", "What was sold stays what was sold; an altered file is never served as the original", "About 2 MB per purchase on the same disk as the database"],
              ["MapLibre over our own tiles", "Mapbox with a custom style; a hosted OpenStreetMap base", "A stock style can only hide layers; tiles cut from the City's own records give the required look, no token, and a close-in view of about 15 KB instead of 440 KB", "We build and host every tile set; a source that blocks the server is copied from the Mac"],
              ["Zoning never simplified", "Shared-edge simplification; clipping zoning to blocks", "The City's layer is not a valid coverage, so simplified output can't be trusted, and simplifying can move a lot's district", "Heavier tiles, so zoning starts at zoom 13"],
              ["The Profile in parts, every response the whole Profile so far", "Each part computing its own figures; streaming one response", "Figures read several parts at once; one record and the full path's own assembly mean no number changes as parts land", "Every response re-assembles the whole Profile"],
              ["A committed copy of FEMA's Chicago flood zones", "Retrying FEMA; a proxy outside Germany", "FEMA refuses the server by location; the copy agreed with live FEMA at 400 of 400 points and answers in microseconds", "A map revision shows only at the next rebuild; data health warns at 200 days"],
              ["Measured LiDAR heights in 3D, never as stories", "Recorded stories × 14 ft; filling missing stories from LiDAR", "Stories cover 52% of buildings and miss tall ones by about 31 ft; LiDAR stories were worse than the records against the Assessor", "One prism per outline, to its highest point"],
              ["A one-way swap, the old UI deleted in the same move", "A stabilization window with ?ui=old", "Two UIs mean every fix twice and a reason never to finish; a parity audit listed what to build, redirect or drop first", "No fallback if a new page broke; two nginx bugs had to be fixed live the same hour"],
              ["Question counts in SQLite, taken by one atomic upsert", "In-memory limits; a transaction per question", "A deploy can't reset them, and a transaction breaks when two requests share the app's one connection", "A table to prune, and a counter per visitor"],
              ["An account reached only by its sign-in identity", "Linking accounts whose emails match", "A provider's email is not proof of ownership; matching on it is a known takeover path", "A person with two providers links them by hand"],
              ["The plan computed from Stripe's state, never written into the role", "Updating the role from each webhook in arrival order", "Stripe doesn't promise order; a late \"active\" could grant Pro forever, and an admin who subscribed would be demoted when it ended", "One extra read of the subscription per webhook"],
              ["A line on a map never marks a lot by itself", "Marking rail land wherever the CTA or federal line crosses it", "In the owner's blind check the land-use code was right 33 of 34 times, each line alone under half", "About 4% of the elevated L is drawn 25–100 ft off its right-of-way"],
              ["A user report replaces only our own estimate", "Applying reports when several agree; a moderator role", "Every change is a person looking at the lot; a government record always wins", "Reviewer time; a fix shows only after the next index build"],
              ["A measured new-construction price, then an open Pro question", "Shipping Deep analysis on the area's median of any age", "The any-age median made a 3-flat bid $49,000; the measured premium is the input that decides the answer", "For most areas the premium is carried over from the North Side, and the line says so"],
              ["A deterministic chat audit before any prompt change", "An LLM judge; extending the existing query set", "Regexes and set differences give a rerun that compares; Sonnet grading Sonnet is uncalibrated", "The scorer was tuned on 19 answers"],
              ["Sentry release and source maps from the server's own image build", "Uploading from CI's build; a token as a build argument", "CI's bundle differs from the served one; build arguments stay in the image history", "A bad token silently skips the upload rather than failing the deploy"],
            ]}
          />
          <SinceReplaced date="November 12–14, 2026">
            Rows above that were later replaced: Deck.gl + Mapbox by MapLibre over our own tiles (decision Items 90–91);
            Google-only sign-in by Google, Apple or Microsoft, an account reached only by its sign-in identity (decision
            Item 121); the 10-message limit and in-memory chat limits by durable question counts in SQLite (Item 120); and the
            $25 per-report wedge by Pro at $19 a month (Item 123). The rows after &ldquo;Keep the first render&rdquo; are from
            November 2026.
          </SinceReplaced>

          {/* ── 22. At Scale ── */}
          <SectionHeading id="scale">At Scale</SectionHeading>
          <P>
            Current architecture optimized for single-user deployment on a single 8GB VPS. Here's what changes at 1,000x users:
          </P>
          <WideTable
            headers={["Component", "Current Approach", "At 1,000x Users"]}
            rows={[
              ["Database", "SQLite (single writer, WAL mode)", "PostgreSQL with connection pooling (pgBouncer). Index on created_at for admin queries. Message blob cleanup policy (TTL)"],
              ["Auth", "Google, Apple or Microsoft sign-in; single-process JWT; question counts in SQLite", "Redis or Postgres for counters and burst limits. JWT key rotation"],
              ["Geocoding", "Census Geocoder (per-IP rate limit)", "Cache results in local DB. At high volume, use a local geocoding database (Pelias) or paid API with higher limits"],
              ["Embedding inference", "CPU-bound via sentence-transformers", "GPU-accelerated (ONNX runtime or TensorRT). Batch queries. Cache embeddings for repeated queries"],
              ["Map data", "2,500 crime rows per query", "Geo-hexagon binning (H3) for dense areas. Dynamic limits based on viewport bounds. Server-side clustering"],
              ["LLM costs", "~$0.05 per query (Sonnet)", "Prompt caching for repeated system prompts. Haiku fallback for simple queries. Per-user quotas"],
              ["Streaming", "Single-process FastAPI", "Load balancer with sticky sessions. Connection limits. Graceful shutdown on deploy"],
              ["Vector search", "Single Qdrant instance (Docker)", "Qdrant cluster with replicas. Quantized vectors (scalar/product). Collection aliases for zero-downtime reindexing"],
              ["Rate limiting", "Durable per-visitor question counts and spend caps in SQLite; an in-memory burst guard", "Redis-backed sliding window. Token budget per tier with rollover. Abuse detection"],
              ["Domain orchestrators", "Direct API calls per request", "Response caching by (location, time_range). Pre-computed property/regulatory profiles for hot addresses"],
              ["Conversation history", "Full list, no pagination", "Paginated + archived. Move old conversations to cold storage. Search via full-text index"],
              ["Admin queries", "Full-table scans in SQLite", "Materialized views for overview/timeseries. Dedicated analytics DB (ClickHouse or TimescaleDB)"],
              ["Context window", "Full history in synthesis prompt", "Sliding window with summarization. Older turns compressed to 1-2 sentences each"],
              ["Frontend section cache", "In-memory Map (14,600 entries)", "IndexedDB or Redis. LRU eviction for rarely-accessed sections"],
            ]}
          />

          <div className="mt-16 pt-8 border-t border-nx-ink/5">
            <p className="nx-muted text-body">
              ~3,400 backend tests, 809 frontend tests. 16,584 code chunks indexed (current through June 17, 2026). ~882k parcels in the discovery index, 604k lot outlines on our own map.
              25+ live datasets. 4 domain orchestrators. Property Profile in six tabs + cited chat + discovery + Saved,
              scored on a 12-parcel public benchmark. 138 numbered engineering decisions in the log.
              Built with FastAPI, Claude, Qdrant, React, MapLibre, WeasyPrint, and Stripe. Record last brought up to date November 28, 2026.
              Live at urbanlayerchicago.com.
            </p>
          </div>
        </article>
      </div>
    </AppFrame>
  );
}
