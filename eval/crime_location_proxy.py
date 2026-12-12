"""Gate Q2 without hand labels (decision Item 184): the burglary location rule against what stands on the incident's block.

Jack waived the 200-incident hand check (2026-12-12). This scores the same seeded sample (Item 180) against an
independent source, the Assessor's class of every parcel in the incident's published hundred block. No model calls.
Raw rows and addresses stay local; only counts are written.

    PYTHONPATH=. python -m eval.crime_location_proxy --key <sample_key.json> --index <citywide discovery_index.db>

**Rule, fixed and committed before the first run.**
- *Block.* The City's block label ("012XX N MILWAUKEE AVE") is matched to parcel addresses with the same direction,
  street (suffix included) and hundred: both sides of the street. The incident's shifted point is not used.
- *Unit of count.* One distinct address (a condo building with 100 unit PINs counts once). Per-PIN is reported beside it.
- *Classes.* Residential: major class 2, 3 and 9, except mixed-use. Non-residential: major class 4 to 8 and exempt (EX).
  Mixed-use (2-12, 3-18) counts in the denominator for neither side. Not counted at all, because nothing stands there to
  burgle: vacant land (class 1, 5-90, railroad, anything the index flags vacant).
- *Unambiguous.* At least 80% of counted addresses on one side. Otherwise "ambiguous"; no parcel matched is "no match".
- *Score.* On unambiguous blocks only: rule residential vs block residential, rule commercial vs block non-residential.
  Incidents the rule leaves unassigned make no claim and are not scored (also reported counted as disagreement).
  Q2 passes at >= 90%.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

from backend.crime_patterns.categories import location_class
from eval.crime_categories import _get, wilson

UNAMBIGUOUS = 0.80
GATE = 0.90
MIXED = {"2-12", "3-18"}
_SUFFIX = {"AV": "AVE", "AVENUE": "AVE", "STREET": "ST", "BOULEVARD": "BLVD", "BL": "BLVD", "DRIVE": "DR", "ROAD": "RD",
           "PLACE": "PL", "COURT": "CT", "TERRACE": "TER", "PARKWAY": "PKWY", "PW": "PKWY", "LANE": "LN", "HIGHWAY": "HWY"}
_ADDRESS = re.compile(r"^\s*(\d+)(?:\s*-\s*\d+)?\s+([NSEW])\s+(.+?)\s*$")
_BLOCK = re.compile(r"^\s*(\d+)XX\s+([NSEW])\s+(.+?)\s*$")


def _street(name: str) -> str:
    words = re.sub(r"[^A-Z0-9 ]+", " ", name.upper()).split()
    if words:
        words[-1] = _SUFFIX.get(words[-1], words[-1])
    return " ".join(words)


def block_key(label: str) -> tuple[int, str, str] | None:
    m = _BLOCK.match((label or "").upper())
    return (int(m[1]), m[2], _street(m[3])) if m else None


def address_key(address: str) -> tuple[int, str, str] | None:
    m = _ADDRESS.match((address or "").upper().lstrip("~ "))
    return (int(m[1]) // 100, m[2], _street(m[3])) if m else None


def parcel_side(cls: str | None, vacant: bool) -> str | None:
    """'res', 'non', 'mixed', or None when the parcel isn't counted."""
    c = (cls or "").upper().strip()
    if vacant or not c or c == "RR" or c.startswith("1-") or c == "5-90":
        return None
    if c in MIXED:
        return "mixed"
    if c == "EX":
        return "non"
    if c[0] in "239":
        return "res"
    if c[0] in "45678":
        return "non"
    return None


def block_verdict(sides: list[str]) -> str:
    """'residential', 'commercial', 'ambiguous' or 'no_match' for the counted parcels or addresses of one block."""
    if not sides:
        return "no_match"
    n = Counter(sides)
    if n["res"] / len(sides) >= UNAMBIGUOUS:
        return "residential"
    if n["non"] / len(sides) >= UNAMBIGUOUS:
        return "commercial"
    return "ambiguous"


def load_blocks(index: Path, wanted: set) -> tuple[dict, dict]:
    """Per wanted block: sides by distinct address (mixed if its parcels disagree) and sides by PIN."""
    by_addr: dict = defaultdict(lambda: defaultdict(set))
    by_pin: dict = defaultdict(list)
    con = sqlite3.connect(f"file:{index}?mode=ro", uri=True)
    for (attrs,) in con.execute("select attrs from parcels"):
        a = json.loads(attrs)
        k = address_key(a.get("address"))
        if k not in wanted:
            continue
        side = parcel_side(a.get("class"), bool(a.get("is_vacant")))
        if side:
            by_addr[k][a["address"]].add(side)
            by_pin[k].append(side)
    addr = {k: [next(iter(s)) if len(s) == 1 else "mixed" for s in v.values()] for k, v in by_addr.items()}
    return addr, by_pin


def score(rows: list[dict], sides: dict) -> dict:
    """rows: {block, rule}. Counts only."""
    verdicts: Counter = Counter()
    tab: Counter = Counter()
    for r in rows:
        v = block_verdict(sides.get(block_key(r["block"]), []))
        verdicts[v] += 1
        if v in ("residential", "commercial"):
            tab[(r["rule"], v)] += 1
    scored = sum(n for (rule, _), n in tab.items() if rule != "unassigned")
    agree = sum(n for (rule, v), n in tab.items() if rule == v)
    with_unassigned = sum(tab.values())
    lo, hi = wilson(agree, scored) if scored else (0.0, 0.0)
    return {"blocks": dict(verdicts), "scored": scored, "agree": agree, "agreement": agree / scored if scored else None,
            "wilson95": [lo, hi], "agreement_counting_unassigned": agree / with_unassigned if with_unassigned else None,
            "table": {f"rule={r} block={v}": n for (r, v), n in sorted(tab.items())},
            "by_rule": {r: [tab[(r, r)], sum(n for (rr, _), n in tab.items() if rr == r)] for r in ("residential", "commercial")}}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", required=True, help="sample_key.json from `eval.crime_categories draw`")
    ap.add_argument("--index", required=True, help="citywide discovery_index.db")
    ap.add_argument("--out", default="eval/results/2026-12-11-crime-categories/location_proxy.json")
    a = ap.parse_args()
    key = json.loads(Path(a.key).read_text())
    ids = ",".join(f"'{int(v['id'])}'" for v in key.values())
    blocks = {r["id"]: r["block"] for r in _get(f"select id, block where id in ({ids}) limit 1000")}
    rows, missing = [], 0
    for v in key.values():
        if v["id"] not in blocks:
            missing += 1
            continue
        rows.append({"block": blocks[v["id"]], "rule": location_class(v["location_description"])[0].value,
                     "location": v["location_description"]})
    addr, pins = load_blocks(Path(a.index), {block_key(r["block"]) for r in rows} - {None})
    con = sqlite3.connect(f"file:{os.path.abspath(a.index)}?mode=ro", uri=True)
    result = {"index_data_version": con.execute("select data_version from meta").fetchone()[0], "sample": len(key),
              "missing_from_portal": missing, "by_address": score(rows, addr), "by_pin": score(rows, pins)}
    s = result["by_address"]
    s["disagreeing_location_values"] = dict(Counter(
        r["location"] for r in rows if (v := block_verdict(addr.get(block_key(r["block"]), []))) in ("residential", "commercial")
        and r["rule"] != "unassigned" and r["rule"] != v))
    result["q2"] = "PASS" if (s["agreement"] or 0) >= GATE else "FAIL"
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(result, indent=1))
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
