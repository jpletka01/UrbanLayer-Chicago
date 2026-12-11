> **Superseded 2026-12-11 by [`2026-12-11_crime-patterns-prd.md`](2026-12-11_crime-patterns-prd.md)** (PRD v2: horizon, data, validation, legal). Kept for history.

# Crime forecast map — PRD brief (draft, 2026-12-11)

Status: idea, organized for a PRD. No code. Open questions for Jack at the end.

## 1. The idea in one line

Instead of only showing where crimes **happened**, show where a given type of crime is **relatively more likely in the coming week**, block by block, the way a weather map shows tomorrow's rain. Start with common, place-driven crimes (burglary, car theft), not rare ones (homicide).

## 2. What we have today

There is no standalone crime map. Crime shows up in two places, both backward-looking:

| Where | What it shows | Code |
|---|---|---|
| Chat map (safety questions) | Violent incidents in a half-mile ring as dark red dots | `frontend/src/app/chat/ChatMap.tsx`, `chatLens.ts` |
| Profile → Neighborhood tab | Violent crimes per 1,000 residents for the community area, year-over-year badge, violent-vs-property bars | `profile/NeighborhoodTab.tsx`, `neighborhoodModel.ts` |
| Backend | Community-area counts by `primary_type` + arrests, 6 h cache | `backend/retrieval/crime.py` |

Source: City of Chicago **Crimes 2001–Present** (`ijzp-q8t2`): date, type, block-level lat/lon, about a 7-day publishing lag. Owner's earlier call (Item 83): crime is "one of the less important things", so this would be a deliberate step up in its priority.

## 3. What the model actually is

The documentary was almost certainly describing **George Mohler's self-exciting point process** (the model behind **PredPol**, later renamed Geolitica). Mohler is a mathematician who worked at UCLA with anthropologist Jeff Brantingham and Andrea Bertozzi.

**How it works, plainly.** It borrows the model seismologists use for earthquake aftershocks (ETAS, "epidemic-type aftershock sequence"). Crime risk at any spot is two parts added together:

1. **Background** — the slow, steady rate a place has (a block with many garages and alleys has a higher burglary baseline).
2. **Triggered ("aftershocks")** — each new crime briefly raises the risk *nearby* for a while, and that boost fades with distance and time. Burglars come back to a street that worked, a few houses over, within days to weeks. This is the "near-repeat" effect criminologists have measured for decades.

That second part is the "disease spreading" feel you described: each incident is a small outbreak that ripples out and fades.

- Paper: Mohler et al. 2011, LAPD residential burglary data. A 2014 follow-up fit it to ~79,000 violent crimes **in Chicago** (2007–2012).
- Field trial: in LAPD patrol experiments the forecasts were associated with about a 7.4% drop in crime volume. Other claims (e.g. Santa Cruz −27%) are year-over-year comparisons, not controlled results.

**A second, Chicago-specific model worth knowing.** Ishanu Chattopadhyay's team at the University of Chicago (Nature Human Behaviour, 2022) predicted crimes a week ahead in ~1,000 ft tiles across eight US cities including Chicago, burglary and car theft among them. Press called it "90% accurate"; the actual figure is an AUC of ~0.80–0.99 depending on type and place, which is a different and less intuitive metric. The authors explicitly said it should not be used to direct policing.

**The well-known criticism (must shape the design).** Lum & Isaac (2016, "To predict and serve?") showed these models forecast **where police record crime**, not where crime happens. For drug crime in Oakland, the flagged areas were simply where arrests already were, and feeding patrol arrests back in made it worse (a feedback loop). The Markup's 2023 audit of Geolitica in Plainfield, NJ found very poor hit rates for violent crime. LAPD dropped the product.

What this means for us:
- **Burglary, motor vehicle theft, theft and robbery are the right types.** Victims report them for insurance and they are less driven by where police choose to patrol. Drug, weapons and gambling offenses are almost purely enforcement records — never forecast those.
- **Homicide and shootings are too rare at the block-week level** to forecast credibly.
- We are not a policing tool, so there's no patrol feedback loop on our side. The bias in the underlying reports still applies, and the page should say so.

## 4. Who it's for and the question it answers

UrbanLayer's target is small developers and real-estate professionals. The question isn't "where will a crime happen" but:

- "Is this block's burglary or car-theft risk steady, or is it a recent flare-up that will fade?"
- "How does this lot compare to the rest of the area and the city?"
- "Is it trending up or down?"

The **background vs. flare-up split** is the most useful thing the model gives us and something no plain crime map can: a block that's hot only because of three break-ins last week is a different story from one that's always high.

## 5. Map design options

All of these live on the existing Cities: Skylines style basemap (required, Item 80), no satellite, Coastal palette, Lucide icons.

### A. Risk grid (the core layer) — recommended
Chicago cut into ~500 ft hexagons (PredPol used 500 ft boxes; H3 resolution 9 is ~570 ft across). Each cell colored by **relative risk percentile for the chosen crime type over the next 7 days**, in a sequential ramp, with most cells left clear: only the top ~20% get color, so the map reads as "where to pay attention" rather than painting the whole city.
- Why: honest about resolution (no false street-level precision), fast as vector tiles, easy to hover ("Top 5% of Chicago blocks for burglary this week").

### B. Weather-map contours
A smoothed surface drawn as 3–4 nested bands ("elevated / high / very high"), like a radar forecast.
- Looks the most like a forecast; good for the hero or a citywide zoom. Hides cell detail, so pair with A at street zoom (contours zoomed out, hexes zoomed in).

### C. Ripples (the "spreading" view)
Recent incidents (last 30 days) drawn as soft rings whose size and opacity follow the model's own decay: a burglary 3 days ago has a wide bright ring; one 25 days ago a faint small one. Overlapping rings brighten.
- This is the explainer: it *shows* why a cell is hot. Best as an optional "Why is this hot?" layer, or a short animation playing the last 4 weeks forward into the forecast.

### D. Background / flare-up toggle
Same grid as A, with a three-way switch: **Forecast** (both parts), **Steady risk** (background only), **Recent flare-ups** (triggered only). Flare-up cells could carry a small pulse marker.

### E. Time scrubber
A slider across the bottom: past 8 weeks (actual incidents) → "next 7 days" (forecast, visually marked as a forecast, e.g. dashed edge or hatched). Lets a user watch a flare-up start and decay.

### Controls and chrome
- Crime type chips: **Burglary · Car theft · Theft · Robbery** (one at a time; a "property crime" combined option maybe).
- Legend in words, not numbers: "Typical", "2× city typical", "5× city typical", plus the percentile on hover.
- A lot pin (black, per the Profile convention) when opened from a Profile.
- An "How accurate is this?" popover with the backtest result (section 7), always one click away.

### Where it shows up
1. **Profile → Neighborhood tab**: one tile, e.g. "Burglary risk next week: top 15% of Chicago blocks · mostly steady, not a recent flare-up", with a small map preview that opens the full map.
2. **Chat map**: a "forecast" lens when someone asks about safety or a specific crime type, replacing or sitting under today's red dots.
3. **A standalone map page** (optional, later): the full layer set above.

## 6. Data and build sketch

- **Input:** `ijzp-q8t2`, last 2–3 years, per crime type. Block-level coordinates are fine at 500 ft cells.
- **Model:** fit the self-exciting (Hawkes/ETAS) model per type, offline. Open-source implementations exist; no LLM involved, so no model spend.
- **Output:** a nightly or weekly job writes per-cell scores (background, triggered, total, percentile) → vector tiles or a GeoJSON artifact, same pattern as the other committed/derived map layers.
- **The 7-day lag matters.** The City publishes about a week late, and the "aftershock" part of burglary risk fades over days to a few weeks. So a "next 7 days" forecast is really predicting 8–14 days past the newest data, which eats into the model's main advantage. The backtest must be run with the lag built in.

## 7. Proof before we ship (Jack's measured-fill rule)

The model only earns its place if it beats the simple thing. Backtest on 2023–2025, week by week, with the 7-day lag:

| Compare | Measure |
|---|---|
| Self-exciting model | Share of next-week burglaries that fell in the top 5% / 10% of cells ("hit rate"), and calibration (do "2×" cells really see ~2×?) |
| Baseline 1: last 90 days of incidents, smoothed | same |
| Baseline 2: last year's counts per cell | same |

Decision rule (proposal): ship the forecast framing only if the model beats both baselines by a clear margin for that crime type. Otherwise ship option A as a **"where it concentrates"** map from the best baseline — still better than today's dots — and don't call it a forecast. Show the result on the page ("Last year, the top 10% of blocks on this map had 41% of the next week's burglaries") and log it as a decision Item.

## 8. Risks and guardrails

- **Fair housing.** A "crime expected here" map in a real-estate product can read as steering or redlining. Mitigations: block-level relative risk for specific property-crime types, never a single "safe/unsafe" neighborhood verdict; no demographic overlays on the same map; plain wording ("reported burglaries"); worth a short legal read before launch.
- **Reporting bias.** Say on the page that these are reported crimes and that reporting differs by neighborhood. Exclude enforcement-driven types entirely.
- **False precision.** Hexes, percentiles and word bands instead of exact probabilities; the backtest number visible.
- **Freshness.** Show "data through" date and the forecast week; if the job is stale, say so rather than showing an old forecast as current.
- **Not a policing or personal-safety tool.** One line on the page.

## 9. Phasing (sketch)

1. **Phase 0 — backtest only.** Fit the model for burglary and car theft, run section 7, write up the numbers. Go/no-go per crime type.
2. **Phase 1 — Profile tile + chat lens** using the risk grid (A) and the steady/flare-up split (D) as text.
3. **Phase 2 — full map:** contours zoomed out (B), ripples explainer (C), time scrubber (E).
4. Later: more types, monthly re-fit, alerts ("burglary flare-up near your saved lot").

## 10. Open questions for Jack

1. Which surface first: Profile tile, chat lens, or a standalone map page?
2. Is the steady-vs-flare-up split the story you want to lead with, or the single forecast number?
3. Starting types: burglary + car theft only, or add theft and robbery?
4. Keep the existing "where crimes happened" dots alongside, or replace them?
5. Do you want a legal read on the fair-housing framing before Phase 1?

## Sources

- Mohler et al. 2011, self-exciting point process for burglary: https://mshort9.math.gatech.edu/papers/crime3.pdf
- Mohler 2014 (Chicago violent crime) and review of the method: https://arxiv.org/pdf/1708.02647 · https://ar5iv.arxiv.org/html/1708.03579
- CrimeSolutions rating of the PredPol/ETAS field trial (7.4%): https://crimesolutions.ojp.gov/ratedprograms/780
- Chattopadhyay et al. 2022 (UChicago): https://biologicalsciences.uchicago.edu/news/algorithm-predicts-crime-police-bias · preprint https://pdf.arxiv.org/pdf/1911.05647
- Lum & Isaac 2016, "To predict and serve?": https://academic.oup.com/jrssig/article/13/5/14/7029190
- Ensign et al., runaway feedback loops: https://arxiv.org/pdf/1706.09847v1
- The Markup, Geolitica accuracy in Plainfield: https://themarkup.org/show-your-work/2023/10/02/how-we-assessed-the-accuracy-of-predictive-policing-software
- Risk Terrain Modeling, Chicago burglary case study (alternative approach using place features): https://www.huduser.gov/portal/periodicals/cityscpe/vol17num1/ch1.pdf
