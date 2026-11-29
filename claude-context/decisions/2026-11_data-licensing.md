# Data licensing: following each provider's terms (2026-11)

## Item 140: Walk Score is no longer cached (2026-11-29)

- **Status:** built on `fix/walkscore-no-cache`, gates green, not merged.
- **What happened:** while checking the MCP connector's costs (Item 139), Claude read Walk Score's Services Terms of Use ([tile-terms-of-use](https://www.walkscore.com/tile-terms-of-use.shtml), "last modified December 2017", read 2026-11-29). They forbid caching "or otherwise stor[ing] any Walk Score content" without Walk Score's written consent. They also forbid redistribution and bulk download, and require every displayed score to link to Walk Score. `retrieval/neighborhood/walkscore.py` kept each score in memory for 48 hours. Jack approved removing the cache in its own PR.
- **Decision:**
  - `fetch_walkscore` caches nothing; every call asks the API.
  - Without the cache, one Profile view would ask twice: once for the Overview's `walkscore_summary`, and again inside the Neighborhood part's `neighborhood_domain`, which used to find the cached copy.
  - So `neighborhood_domain` gains `include_walkscore` and `main._scorecard_task` gains `walkscore`. When the lookup record already holds the Overview's summary, the Profile's Neighborhood part runs the domain with Walk Score off and carries the Overview's answer over (`profile_parts._keep_walkscore`).
  - The Overview's "not checked" label carries over too. A record rebuilt without the Overview asks Walk Score itself.
- **Cost:** one Walk Score call per Profile view, chat turn that runs the neighborhood domain, and report, against the 5,000-a-day free key.
  - **Over the limit:** a status 41 already raises `WalkScoreError`, and the Profile then says Walk Score wasn't checked (Item 65).
  - **Today's traffic:** with today's traffic (no paying users), the limit is far away.
- **Alternatives:**
  - *Ask Walk Score for written consent to cache, or buy Professional.* Not now: an email or a contract for one tile. Revisit if traffic nears 5,000 calls a day.
  - *Deduplicate concurrent calls with `inflight.shared`.* Not done: the shared task would use the first caller's HTTP client, which that caller closes when it finishes or is cancelled. The duplicate that mattered (Overview plus Neighborhood) is now avoided by design.
  - *Drop Walk Score.* Not asked: it's one Overview tile and a report signal.
- **Not changed here, for the owner to judge:** places that still hold a score after it's fetched.
  - The Profile's lookup record (`profile_parts._records`, 30 min, one page view's parts).
  - The Deep analysis cache (`deep_analysis._cache`, 30 min).
  - A saved chat turn's context (`messages.context_json`, when that turn ran the neighborhood domain).
  - The stored original PDF of a report (`report_renders`).
  The first two are short-lived assembly of one view; the last two are kept for good.
- **Evidence:** `backend/tests/test_neighborhood_walkscore.py` (every call asks the API; the module holds no `TTLCache`). `backend/tests/test_profile_parts.py` (+3: the Neighborhood part runs the domain with `include_walkscore=False` and keeps the Overview's 91; a failed Overview stays "Walk Score" in `data_gaps`; a full answer or a failure passes through unchanged). The full backend suite passes.
- **Revisit if:** Walk Score grants consent or a Professional plan is bought (a cache could return); daily calls approach 5,000; the stored copies above are judged to be storage under the terms.
