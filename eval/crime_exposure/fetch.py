"""Download the public inputs once into the local cache. Aggregates and public geography only; no model calls.

The crime pull is hard-limited to dates before 2025-01-01: the PRD's sealed test data (2025+) is never read here.
"""

from __future__ import annotations

import csv
import io
import json
import os
import time
from pathlib import Path

import httpx

CACHE = Path(os.environ.get("CRIME_EXPOSURE_CACHE", "~/urbanlayer-local-data/crime-exposure")).expanduser()
SEALED_FROM = "2025-01-01"  # nothing on or after this date is ever requested
CRIME_FROM = "2020-12-01"  # start of the first X2 fit window
CITY = "https://data.cityofchicago.org/resource"
COOK = "https://datacatalog.cookcountyil.gov/resource"
TIGER_BLOCKS = "https://www2.census.gov/geo/tiger/TIGER2020/TABBLOCK20/tl_2020_17_tabblock20.zip"
PL_API = "https://api.census.gov/data/2020/dec/pl"
ACS_API = "https://api.census.gov/data/{year}/acs/acs5"
LODES = "https://lehd.ces.census.gov/data/lodes/LODES8/il/wac/il_wac_S000_JT00_{year}.csv.gz"
LODES_YEARS = (2020, 2021, 2022)  # the latest release available at each fold's origin, plus the current one
ACS_YEAR = 2022  # tract geography = 2020 tracts (matches the 2020 blocks); earlier vintages use 2010 tracts
SELECT_YEARS = (2024, 2023)  # Assessor chars: newest year first


def census_key() -> str:
    """CENSUS_API_KEY from the environment or the main checkout's .env (read, never printed; the same key eval/rent_method.py uses)."""
    if os.environ.get("CENSUS_API_KEY"):
        return os.environ["CENSUS_API_KEY"]
    for env in (Path(__file__).resolve().parents[2] / ".env", Path("/Users/jack/projects/chicago/.env")):
        if env.exists():
            for line in env.read_text().splitlines():
                if line.startswith("CENSUS_API_KEY="):
                    return line.split("=", 1)[1].strip().strip('"\'')
    raise SystemExit("CENSUS_API_KEY is not set (the Census API needs a key since 2026)")


def _client() -> httpx.Client:
    h = {"X-App-Token": os.environ["SOCRATA_APP_TOKEN"]} if os.environ.get("SOCRATA_APP_TOKEN") else {}
    return httpx.Client(timeout=180, follow_redirects=True, headers=h)


def _get(c: httpx.Client, url: str, **params):
    for attempt in range(4):
        try:
            r = c.get(url, params=params or None)
            r.raise_for_status()
            return r
        except (httpx.HTTPError, httpx.TransportError) as e:
            if attempt == 3:
                raise RuntimeError(f"GET {url} failed: {type(e).__name__}") from None  # the URL may carry the Census key
            time.sleep(3 * (attempt + 1))


def _page(c: httpx.Client, url: str, select: str, where: str, order: str, page: int = 50000) -> list[dict]:
    out: list[dict] = []
    off = 0
    while True:
        rows = _get(c, url, **{"$select": select, "$where": where, "$order": order, "$limit": page, "$offset": off}).json()
        out += rows
        if len(rows) < page:
            return out
        off += page


def _save(name: str, obj) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    p = CACHE / name
    p.write_text(json.dumps(obj))
    print(f"  {name}: {p.stat().st_size / 1e6:.1f} MB")
    return p


def have(name: str) -> bool:
    return (CACHE / name).exists()


def fetch_crime(c) -> None:
    """The five families' incidents, 2020-12-01 .. 2024-12-31, with the fields classify() and the cell assignment need."""
    where = (f"date >= '{CRIME_FROM}' and date < '{SEALED_FROM}' and (primary_type in ('BURGLARY','MOTOR VEHICLE THEFT','ROBBERY') "
             "or iucr in ('0710','0760'))")
    rows = _page(c, f"{CITY}/ijzp-q8t2.json", "id,date,iucr,primary_type,location_description,latitude,longitude,community_area",
                 where, "id")
    assert all(r["date"] < SEALED_FROM for r in rows), "sealed data in the pull"
    _save("crime.json", rows)


def fetch_blocks(c) -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    z = CACHE / "tabblock20_17.zip"
    if not z.exists():
        with c.stream("GET", TIGER_BLOCKS) as r:
            r.raise_for_status()
            with open(z, "wb") as f:
                for chunk in r.iter_bytes(1 << 20):
                    f.write(chunk)
    print(f"  {z.name}: {z.stat().st_size / 1e6:.1f} MB")
    rows = []
    for county in ("031", "043"):  # Cook; DuPage (the O'Hare annexation)
        r = _get(c, PL_API, get="H1_001N,H1_002N,P1_001N", key=census_key(),
                 **{"for": "block:*", "in": f"state:17 county:{county} tract:*"}).json()
        head, body = r[0], r[1:]
        for row in body:
            d = dict(zip(head, row))
            rows.append([d["state"] + d["county"] + d["tract"] + d["block"], int(d["H1_001N"]), int(d["H1_002N"]), int(d["P1_001N"])])
    _save("pl_blocks.json", rows)  # [geoid, housing units, occupied housing units, residents]


def fetch_lodes(c) -> None:
    import gzip
    for y in LODES_YEARS:
        r = _get(c, LODES.format(year=y))
        rows = list(csv.DictReader(io.StringIO(gzip.decompress(r.content).decode())))
        _save(f"lodes_{y}.json", [[x["w_geocode"], int(x["C000"])] for x in rows if x["w_geocode"].startswith(("17031", "17043"))])


def fetch_acs(c) -> None:
    """Vehicles available by tract (B25046). The workplace-geography commute table (B08601) is published only down to
    the place, not the tract, so candidate 3b gets one citywide drive-to-work factor (Item 182)."""
    out = {}
    for county in ("031", "043"):
        r = _get(c, ACS_API.format(year=ACS_YEAR), get="B25046_001E,B25046_001M", key=census_key(),
                 **{"for": "tract:*", "in": f"state:17 county:{county}"}).json()
        head = r[0]
        for row in r[1:]:
            d = dict(zip(head, row))
            f = lambda k: float(d[k]) if d[k] not in (None, "", "-666666666") else None  # noqa: E731
            out[d["state"] + d["county"] + d["tract"]] = [f("B25046_001E"), f("B25046_001M")]
    _save("acs_tracts.json", out)  # tract -> [aggregate vehicles available, its 90% MOE]
    r = _get(c, ACS_API.format(year=ACS_YEAR), get="B08601_001E,B08601_003E,B08601_004E", key=census_key(),
             **{"for": "place:14000", "in": "state:17"}).json()
    _save("acs_commute_chicago.json", dict(zip(r[0], r[1])))  # workers by workplace in Chicago: total, drove alone, carpooled


def fetch_cta(c) -> None:
    stops = _get(c, f"{CITY}/8pix-ypme.json", **{"$limit": 5000}).json()
    st = {}
    for s in stops:
        st.setdefault(s["map_id"], {"name": s["station_name"], "lat": float(s["location"]["latitude"]),
                                    "lon": float(s["location"]["longitude"])})
    rides = _page(c, f"{CITY}/t2rn-p8d7.json", "station_id,month_beginning,avg_weekday_rides", "month_beginning >= '2019-01-01'",
                  "station_id,month_beginning")
    _save("cta.json", {"stations": st, "rides": [[r["station_id"], r["month_beginning"][:7], float(r["avg_weekday_rides"])]
                                                  for r in rides if r["month_beginning"] < SEALED_FROM]})


def fetch_licenses(c) -> None:
    rows = _page(c, f"{CITY}/r5kz-chrr.json", "account_number,site_number,address,latitude,longitude,license_start_date,"
                 "expiration_date,license_status,license_description",
                 "expiration_date >= '2022-12-01' and latitude is not null and license_status in ('AAI','AAC','')", "id")
    _save("licenses.json", [[r["account_number"], r.get("site_number"), r["address"], float(r["latitude"]), float(r["longitude"]),
                              r["license_start_date"][:10], r["expiration_date"][:10], r.get("license_description")]
                             for r in rows if r.get("license_start_date") and r.get("expiration_date")])


def fetch_assessor(c) -> None:
    """Residential chars (class 2, <= 6 units): the newest year's card-1 row per PIN. Plus Commercial Valuation units."""
    chars = {}
    for y in SELECT_YEARS:
        rows = _page(c, f"{COOK}/x54s-btds.json", "pin,class,char_apts,pin_num_cards,char_yrblt", f"year={y} and card=1", "pin")
        for r in rows:
            chars.setdefault(r["pin"], [r.get("class"), r.get("char_apts"), r.get("pin_num_cards"), r.get("char_yrblt")])
    _save("assessor_chars.json", chars)
    comm = _page(c, f"{COOK}/csik-bsws.json", "keypin,pins,year,class_es,tot_units,studiounits,_1brunits,_2brunits,_3brunits,_4brunits,"
                 "yearbuilt,property_type_use", "year >= 2021", "keypin,year")
    _save("assessor_units_multi.json", comm)


FETCHERS = {"crime": fetch_crime, "blocks": fetch_blocks, "lodes": fetch_lodes, "acs": fetch_acs, "cta": fetch_cta,
            "licenses": fetch_licenses, "assessor": fetch_assessor}


def run(which: list[str]) -> None:
    with _client() as c:
        for name in which or FETCHERS:
            print("fetch", name)
            FETCHERS[name](c)
