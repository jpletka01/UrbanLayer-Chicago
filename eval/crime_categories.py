"""Crime patterns step 0.2 (PRD C5.4, decision Item 180): the location rule's hand check (Q2) and the Aug 2024 continuity test (Q3).

Queries the City's ``ijzp-q8t2`` live (aggregates, and one seeded 200-incident sample). No model calls. Raw rows and the
labels stay OUT of git: every output goes to ``--out`` (default ``eval/results/2026-12-11-crime-categories/``, whose
raw files are git-ignored); only the printed numbers go in the decision Item.

    PYTHONPATH=. python -m eval.crime_categories locations  [--out DIR]   # every location value since 2019 -> its rule
    PYTHONPATH=. python -m eval.crime_categories continuity [--out DIR]   # Q3
    PYTHONPATH=. python -m eval.crime_categories draw       [--out DIR]   # seeded 200 -> label sheet + answer key
    PYTHONPATH=. python -m eval.crime_categories score LABELS.json [--out DIR]   # Q2

**Q3 rule.** For each series, a quasi-Poisson regression on a window of 12 months either side of Aug 2024
(2023-08 .. 2025-07): log mean = intercept + linear trend + two seasonal harmonics + a step at 2024-08; robust (sandwich)
standard errors. The step is a *shift* only if all three hold: (i) its 95% CI excludes 0; (ii) its size exceeds the 95th
percentile of the sizes of placebo steps (the same model at every month 2022-07 .. 2023-08, whose windows never touch
Aug 2024; this is the test's own noise from real year-to-year movement); (iii) it is at least 10% (the PRD says
"significant"; a smaller change is not one a re-coding could be told from). Reported with each criterion so the call
can be re-read. A first attempt (+-18 months, placebos from 2020-07) is kept as a variant: its placebo windows span the
2020-21 swings, which made the placebo bar absurd (a 270% "step" for commercial burglary), so it is not the primary.
"""

from __future__ import annotations

import argparse
import html
import json
import math
import os
import random
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from backend.crime_patterns.categories import classify, location_class

DATASET = "https://data.cityofchicago.org/resource/ijzp-q8t2.json"
OUT = Path("eval/results/2026-12-11-crime-categories")
SEED = 180
SAMPLE_N = 200
STEP = "2024-08"
HALF_WINDOW = 12
PLACEBO_FROM = "2022-07"  # placebo windows start after the 2020-21 swings (the first attempt used 18 months from 2020-07)
VARIANTS = {"primary: +-12 months, placebos 2022-07+": (12, "2022-07"), "narrow: +-6 months": (6, "2022-07"),
            "first attempt: +-18 months, placebos 2020-07+ (incl. 2020-21)": (18, "2020-07")}
GARAGE = {"RESIDENCEGARAGE"}
LAST_MONTH = "2026-11"  # last complete month in the pull


def _get(query: str) -> list[dict]:
    import httpx
    headers = {"X-App-Token": os.environ["SOCRATA_APP_TOKEN"]} if os.environ.get("SOCRATA_APP_TOKEN") else {}
    r = httpx.get(DATASET, params={"$query": query}, headers=headers, timeout=120)
    r.raise_for_status()
    return r.json()


def pull_monthly() -> list[dict]:
    return _get("select date_trunc_ym(date) as m, iucr, location_description, count(*) as n where date >= '2019-01-01' "
                "and date < '2026-12-01' and (primary_type in ('BURGLARY','MOTOR VEHICLE THEFT','ROBBERY') or iucr='0710') "
                "group by m, iucr, location_description limit 100000")


# --- locations ----------------------------------------------------------------------------------------------------
def cmd_locations(out: Path) -> None:
    rows = _get("select location_description, count(*) as n where date >= '2019-01-01' and iucr in "
                "('0610','0620','0630','0650') group by location_description limit 5000")
    by_class: Counter = Counter()
    unknown = []
    for r in rows:
        loc = r.get("location_description")
        cls, known = location_class(loc)
        by_class[cls.value] += int(r["n"])
        if not known:
            unknown.append((loc, int(r["n"])))
    total = sum(by_class.values())
    print(f"{len(rows)} distinct location values, {total} burglary incidents since 2019")
    for k, v in by_class.most_common():
        print(f"  {k:12s} {v:7d} {v / total:6.1%}")
    print("values with no rule (blank or new):", unknown or "none")


# --- Q3 -----------------------------------------------------------------------------------------------------------
def monthly_series(rows: list[dict]) -> dict[str, dict[str, int]]:
    s: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        m = r["m"][:7]
        n = int(r["n"])
        loc = r.get("location_description")
        c = classify(r["iucr"], None, loc)
        if c.category == 1:
            s["cat1"][m] += n
            if "".join(ch for ch in (loc or "").upper() if ch.isalnum()) in GARAGE:
                s["cat1_garage"][m] += n
            else:
                s["cat1_no_garage"][m] += n
        elif c.category == 2:
            s["cat2"][m] += n
        elif c.category == 3 and c.subseries == "completed":
            s["cat3"][m] += n
        elif c.category == 5:
            s["cat5"][m] += n
        elif c.category == 4:
            s["cat4"][m] += n
    return s


def _months(start: str, end: str) -> list[str]:
    y, m = int(start[:4]), int(start[5:])
    out = []
    while f"{y:04d}-{m:02d}" <= end:
        out.append(f"{y:04d}-{m:02d}")
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def _shift(m: str, k: int) -> str:
    i = int(m[:4]) * 12 + int(m[5:]) - 1 + k
    return f"{i // 12:04d}-{i % 12 + 1:02d}"


def step_fit(series: dict[str, int], step: str, before: int = HALF_WINDOW, after: int = HALF_WINDOW):
    """Quasi-Poisson step estimate (log scale) with a sandwich SE, or None if the window isn't in the data."""
    months = _months(_shift(step, -before), _shift(step, after - 1))
    if months[0] < "2019-01" or months[-1] > LAST_MONTH:
        return None
    y = np.array([series.get(m, 0) for m in months], float)
    t = np.arange(len(months), dtype=float) - before
    mo = np.array([int(m[5:]) for m in months])
    X = np.column_stack([np.ones_like(t), t / 12.0, np.sin(2 * np.pi * mo / 12), np.cos(2 * np.pi * mo / 12),
                         np.sin(4 * np.pi * mo / 12), np.cos(4 * np.pi * mo / 12), (t >= 0).astype(float)])
    beta = np.zeros(X.shape[1])
    beta[0] = math.log(max(y.mean(), 0.5))
    for _ in range(50):  # IRLS
        mu = np.exp(X @ beta)
        z = X @ beta + (y - mu) / mu
        XtW = X.T * mu
        new = np.linalg.solve(XtW @ X, XtW @ z)
        if np.max(np.abs(new - beta)) < 1e-10:
            beta = new
            break
        beta = new
    mu = np.exp(X @ beta)
    bread = np.linalg.inv((X.T * mu) @ X)
    meat = (X.T * (y - mu) ** 2) @ X
    n, p = X.shape
    cov = bread @ meat @ bread * n / (n - p)
    return beta[-1], math.sqrt(cov[-1, -1])


def continuity(series: dict[str, int], half: int = HALF_WINDOW, placebo_from: str = PLACEBO_FROM) -> dict:
    b, se = step_fit(series, STEP, half, half)
    placebos = []
    for m in _months(placebo_from, STEP):
        f = step_fit(series, m, half, half)
        if f and _shift(m, half - 1) < STEP:  # the placebo's window never touches Aug 2024
            placebos.append(abs(f[0]))
    p95 = float(np.percentile(placebos, 95))
    lo, hi = b - 1.96 * se, b + 1.96 * se
    crit = {"ci_excludes_zero": lo > 0 or hi < 0, "beyond_placebo_p95": abs(b) > p95, "at_least_10pct": abs(math.expm1(b)) >= 0.10}
    return {"step_pct": 100 * math.expm1(b), "ci_pct": (100 * math.expm1(lo), 100 * math.expm1(hi)),
            "placebo_n": len(placebos), "placebo_p95_pct": 100 * math.expm1(p95), "placebo_max_pct": 100 * math.expm1(max(placebos)),
            "criteria": crit, "shift": all(crit.values())}


def _diagnostics(rows: list[dict], series: dict) -> None:
    """Mechanism checks that don't depend on the trend model: composition (garage share), the first months, and where the
    new vehicle codes land."""
    def blk(k, a, b):
        return sum(series[k].get(m, 0) for m in _months(a, b))
    print("== garage share of category 1, by 12 months from Aug")
    shares = []
    for y in range(2021, 2026):
        a, b = f"{y}-08", f"{y + 1}-07"
        g, t = blk("cat1_garage", a, b), blk("cat1", a, b)
        shares.append((g, t))
        print(f"  {a}..{b}: {g}/{t} = {g / t:.1%}")
    def z(i):
        (g1, t1), (g2, t2) = shares[i], shares[i + 1]
        p = (g1 + g2) / (t1 + t2)
        return (g2 / t2 - g1 / t1) / math.sqrt(p * (1 - p) * (1 / t1 + 1 / t2))
    print(f"  z, Aug 2023-24 -> Aug 2024-25 (the break): {z(2):+.2f};  placebo year pairs: {[round(z(i), 2) for i in (0, 1, 3)]}")
    for k in ("cat1", "cat1_garage", "cat5"):
        def ratio(y):
            return (sum(series[k].get(m, 0) for m in (f"{y}-08", f"{y}-09", f"{y}-10")) / 3) / (blk(k, f"{y}-02", f"{y}-07") / 6)
        print(f"  {k}: mean(Aug-Oct)/mean(Feb-Jul): 2022 {ratio(2022):.2f}  2023 {ratio(2023):.2f}  2024 {ratio(2024):.2f} (the break year)")
    loc: Counter = Counter()
    for r in rows:
        if r["m"][:7] >= STEP and r["iucr"] in ("0710", "0760"):
            loc[location_class(r.get("location_description"))[0].value] += int(r["n"])
    tot = sum(loc.values())
    print("== where the vehicle codes (0710/0760) land since Aug 2024:", {k: f"{v / tot:.1%}" for k, v in loc.items()},
          f"({loc['residential']} residential incidents over {len(_months(STEP, LAST_MONTH))} months)")


def cmd_continuity(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    rows = pull_monthly()
    (out / "monthly_aggregates.json").write_text(json.dumps(rows))
    series = monthly_series(rows)
    result = {}
    for label, (half, pfrom) in VARIANTS.items():
        print(f"== {label}")
        for name in ("cat1", "cat2", "cat3", "cat5", "cat1_garage", "cat1_no_garage"):
            r = continuity(series[name], half, pfrom)
            pre = sum(series[name].get(m, 0) for m in _months(_shift(STEP, -half), _shift(STEP, -1)))
            post = sum(series[name].get(m, 0) for m in _months(STEP, _shift(STEP, half - 1)))
            c = r["criteria"]
            result.setdefault(label, {})[name] = {"pre": pre, "post": post, **{k: v for k, v in r.items() if k != "criteria"}, **{k: bool(v) for k, v in c.items()}}
            print(f"{name:15s} pre={pre:6d} post={post:6d} step={r['step_pct']:+6.1f}% CI [{r['ci_pct'][0]:+.1f}, {r['ci_pct'][1]:+.1f}] "
                  f"placebo p95 {r['placebo_p95_pct']:.1f}% max {r['placebo_max_pct']:.1f}% (n={r['placebo_n']})  "
                  f"CI0={c['ci_excludes_zero']} >p95={c['beyond_placebo_p95']} >=10%={c['at_least_10pct']}  SHIFT={r['shift']}")
    _diagnostics(rows, series)
    c4 = {m: series["cat4"].get(m, 0) for m in _months("2024-01", "2024-12")}
    print("category 4 by month, 2024:", c4)
    (out / "continuity.json").write_text(json.dumps(result, indent=1))


# --- Q2 -----------------------------------------------------------------------------------------------------------
def cmd_draw(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    rows = _get("select id, case_number, date, block, iucr, description, location_description, latitude, longitude "
                "where date >= '2025-01-01' and date < '2026-01-01' and iucr in ('0610','0620','0630','0650') "
                "and latitude is not null order by id limit 50000")
    pick = random.Random(SEED).sample(rows, SAMPLE_N)
    key, sheet = {}, []
    for i, r in enumerate(pick, 1):
        cls, _ = location_class(r.get("location_description"))
        key[str(i)] = {"id": r["id"], "location_description": r.get("location_description"), "rule": cls.value}
        sheet.append({"n": i, "block": r["block"], "date": r["date"][:10], "offense": r["description"],
                      "lat": float(r["latitude"]), "lon": float(r["longitude"])})
    (out / "sample_key.json").write_text(json.dumps(key, indent=1))
    (out / "label_sheet.html").write_text(_sheet_html(sheet))
    print(f"{len(rows)} 2025 non-vehicle burglaries with coordinates; seed {SEED}; drew {SAMPLE_N}")
    print("rule split of the sample:", dict(Counter(v["rule"] for v in key.values())))
    print("sheet:", (out / "label_sheet.html").resolve())


def _sheet_html(sheet: list[dict]) -> str:
    rows = []
    for s in sheet:
        sat = f"https://www.google.com/maps/@?api=1&map_action=map&center={s['lat']},{s['lon']}&zoom=19&basemap=satellite"
        sv = f"https://www.google.com/maps/@?api=1&map_action=pano&viewpoint={s['lat']},{s['lon']}"
        rows.append(f"<tr data-n='{s['n']}'><td>{s['n']}</td><td>{html.escape(s['block'])}</td><td>{s['date']}</td>"
                    f"<td>{html.escape(s['offense'])}</td><td><a href='{sat}' target='_blank' rel='noopener'>Satellite</a> · "
                    f"<a href='{sv}' target='_blank' rel='noopener'>Street View</a></td><td class='o'>"
                    + "".join(f"<label><input type='radio' name='r{s['n']}' value='{v}'>{t}</label>" for v, t in
                              (("home", "Home"), ("business", "Business / institution"), ("neither", "Not a building"), ("cant_tell", "Can't tell")))
                    + "</td></tr>")
    return f"""<!doctype html><meta charset=utf-8><title>Burglary location check (200)</title>
<style>body{{font:14px system-ui;margin:24px;max-width:1100px}}td,th{{padding:6px 10px;border-bottom:1px solid #ddd;text-align:left;vertical-align:top}}
label{{margin-right:12px;white-space:nowrap}}.done{{background:#f1f8f1}}#bar{{position:sticky;top:0;background:#fff;padding:8px 0}}</style>
<h2>Burglary location check</h2>
<p>For each incident, open the satellite view and Street View at the published point and say what stands there: a <b>home</b>
(house, apartment building, its garage/porch/yard), a <b>business or institution</b> (shop, office, restaurant, school, church...),
<b>not a building</b> (street, alley, vacant lot, park, parking with no building) or <b>can't tell</b>. The point is the City's block-level
shifted location, so judge the block's setting, not an address. Your picks save in this browser as you go.</p>
<div id=bar><span id=count></span> <button onclick=dl()>Download labels.json</button></div>
<table><tr><th>#<th>Block<th>Date<th>Offense<th>Look<th>Your label</tr>{''.join(rows)}</table>
<script>
const KEY='crime-labels-180';let L=JSON.parse(localStorage.getItem(KEY)||'{{}}');
function paint(){{let n=0;document.querySelectorAll('tr[data-n]').forEach(tr=>{{const k=tr.dataset.n;
 tr.querySelectorAll('input').forEach(i=>i.checked=(L[k]===i.value));tr.classList.toggle('done',!!L[k]);if(L[k])n++}});
 document.getElementById('count').textContent=n+' of {len(sheet)} labelled'}}
document.addEventListener('change',e=>{{if(e.target.type==='radio'){{L[e.target.name.slice(1)]=e.target.value;localStorage.setItem(KEY,JSON.stringify(L));paint()}}}});
function dl(){{const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(L,null,1)],{{type:'application/json'}}));a.download='labels.json';a.click()}}
paint()</script>"""


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def cmd_score(labels_path: Path, out: Path) -> None:
    labels = json.loads(labels_path.read_text())
    key = json.loads((out / "sample_key.json").read_text())
    want = {"residential": "home", "commercial": "business", "unassigned": "neither"}
    tab: Counter = Counter()
    for n, k in key.items():
        lab = labels.get(n)
        if lab:
            tab[(k["rule"], lab)] += 1
    answered = sum(tab.values())
    cant = sum(v for (r, lab), v in tab.items() if lab == "cant_tell")
    agree = sum(v for (r, lab), v in tab.items() if want[r] == lab)
    n = answered - cant
    lo, hi = wilson(agree, n)
    print(f"labelled {answered}/{len(key)}; can't tell {cant}; scored {n}")
    print(f"AGREEMENT {agree}/{n} = {agree / n:.1%} (95% Wilson [{lo:.1%}, {hi:.1%}]);  Q2 gate >= 90%: {'PASS' if agree / n >= 0.9 else 'FAIL'}")
    print(f"  counting can't-tell as disagreement: {agree}/{answered} = {agree / answered:.1%}")
    for r in want:
        tot = sum(v for (rr, lab), v in tab.items() if rr == r and lab != "cant_tell")
        ok = tab.get((r, want[r]), 0)
        if tot:
            print(f"  rule={r:12s} agree {ok}/{tot} = {ok / tot:.1%}")
    print("disagreements by (rule, label):", {f"{r}->{lab}": v for (r, lab), v in sorted(tab.items()) if lab != "cant_tell" and want[r] != lab})
    wrong = Counter(k["location_description"] for n_, k in key.items() if labels.get(n_) not in (None, "cant_tell") and want[k["rule"]] != labels[n_])
    print("location values behind the disagreements:", dict(wrong))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["locations", "continuity", "draw", "score"])
    ap.add_argument("labels", nargs="?")
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args()
    out = Path(a.out)
    {"locations": lambda: cmd_locations(out), "continuity": lambda: cmd_continuity(out), "draw": lambda: cmd_draw(out),
     "score": lambda: cmd_score(Path(a.labels), out)}[a.cmd]()


if __name__ == "__main__":
    main()
