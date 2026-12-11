"""Geography and parcel inputs: city, Census blocks, parcels (units, areas, polygons), footprints, H3 cells.

Everything that is a *share* (a parcel's split across cells, a block's area split) is computed in lon/lat: the
distortion is uniform over one block or lot, so ratios are unaffected. Absolute areas (a cell's land in the city) use
Illinois State Plane East (EPSG:3435, feet).
"""

from __future__ import annotations

import json
import sqlite3
import zipfile
from pathlib import Path

import h3
import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import Polygon, shape
from shapely.ops import transform, unary_union
from shapely.prepared import prep
from shapely.strtree import STRtree

from .fetch import CACHE

REPO = Path(__file__).resolve().parents[2]
LOCAL = Path("/Users/jack/urbanlayer-local-data/2026-11-16-rail")  # the citywide Discovery index of 2026-11-16 (Item 128)
INDEX_DB = LOCAL / "discovery_index.db"
SOURCES_DB = LOCAL / "discovery_lot_sources.db"
PTAX_DB = Path("/Users/jack/projects/chicago/backend/data/ptaxsim.db")
FT2_PER_DEG2 = 364_000 * 271_000  # lon/lat degree-squared to ft^2 near 41.9N (a uniform scale: only ratios use it)
T3435 = Transformer.from_crs(4326, 3435, always_xy=True)
SQFT_PER_KM2 = 10_763_910.4
_APT_WORDS = {"One": 1, "Two": 2, "Three": 3, "Four": 4, "Five": 5, "Six": 6}  # as backend/discovery/index_build.py

_cell_poly_cache: dict[str, Polygon] = {}


def load_city() -> tuple[dict[int, object], object]:
    g = json.loads((REPO / "ingestion/data/community_areas.geojson").read_text())
    cas = {f["properties"]["community_area"]: shape(f["geometry"]) for f in g["features"]}
    return cas, unary_union(list(cas.values()))


def cell_poly(cell: str) -> Polygon:
    p = _cell_poly_cache.get(cell)
    if p is None:
        p = _cell_poly_cache[cell] = Polygon([(lng, lat) for lat, lng in h3.cell_to_boundary(cell)])
    return p


def cells_of_bbox(geom, res: int) -> set[str]:
    """Candidate cells a polygon touches: its bbox corners' cells, its centroid's, and every cell centered inside it."""
    x0, y0, x1, y1 = geom.bounds
    out = {h3.latlng_to_cell(y, x, res) for x, y in ((x0, y0), (x0, y1), (x1, y0), (x1, y1))}
    c = geom.representative_point()
    out.add(h3.latlng_to_cell(c.y, c.x, res))
    if len(out) > 1 or geom.area * FT2_PER_DEG2 > 0.05 * h3.cell_area(next(iter(out)), "m^2") * 10.7639:
        try:
            out |= set(h3.geo_to_cells(geom.__geo_interface__, res))
        except Exception:  # noqa: BLE001  (degenerate geometry)
            pass
    return out


def area_shares(geom, res: int, whole_tol: float = 0.999) -> dict[str, float]:
    """Share of ``geom``'s area in each cell; a cell holding >= ``whole_tol`` of it takes all (a sliver across an edge isn't a split)."""
    cells = cells_of_bbox(geom, res)
    if len(cells) == 1:
        return {next(iter(cells)): 1.0}
    total = geom.area
    if total <= 0:
        c = geom.representative_point()
        return {h3.latlng_to_cell(c.y, c.x, res): 1.0}
    g = shapely.make_valid(geom) if not geom.is_valid else geom
    parts = {}
    for cell in cells:
        a = g.intersection(cell_poly(cell)).area
        if a > 0:
            parts[cell] = a
    s = sum(parts.values())
    if s <= 0:
        c = geom.representative_point()
        return {h3.latlng_to_cell(c.y, c.x, res): 1.0}
    parts = {c: a / s for c, a in parts.items()}
    top = max(parts, key=parts.get)
    return {top: 1.0} if parts[top] >= whole_tol else parts


def load_blocks(cas_union) -> list[dict]:
    """Census 2020 blocks whose internal point lies in Chicago: geoid, polygon (lon/lat), H1 total/occupied, P1."""
    import shapefile

    pl = {g: (h, ho, p) for g, h, ho, p in json.loads((CACHE / "pl_blocks.json").read_text())}
    city = prep(cas_union)
    out = []
    with zipfile.ZipFile(CACHE / "tabblock20_17.zip") as z:
        base = next(n for n in z.namelist() if n.endswith(".shp"))[:-4]
        r = shapefile.Reader(shp=z.open(base + ".shp"), dbf=z.open(base + ".dbf"), shx=z.open(base + ".shx"))
        fields = [f[0] for f in r.fields[1:]]
        ix = {n: i for i, n in enumerate(fields)}
        for sr in r.iterShapeRecords():
            rec = sr.record
            if rec[ix["COUNTYFP20"]] not in ("031", "043"):
                continue
            lat, lon = float(rec[ix["INTPTLAT20"]]), float(rec[ix["INTPTLON20"]])
            if not city.contains(shapely.geometry.Point(lon, lat)):
                continue
            geoid = rec[ix["GEOID20"]]
            h, ho, p = pl.get(geoid, (0, 0, 0))
            out.append({"geoid": geoid, "geom": shape(sr.shape.__geo_interface__), "H": h, "Hocc": ho, "P": p,
                        "aland": float(rec[ix["ALAND20"]] or 0)})
    return out


def _units_from_chars(row: list) -> int | None:
    apts, cards = row[1], row[2]
    if isinstance(apts, str):
        apts = apts.strip()
        if apts in _APT_WORDS:
            return _APT_WORDS[apts]
        if apts == "None":
            try:
                return 1 if int(float(cards or 1)) <= 1 else None
            except ValueError:
                return 1
    try:
        return int(float(apts))
    except (TypeError, ValueError):
        return None


SINGLE_FAMILY_CLASSES = {"2-02", "2-03", "2-04", "2-05", "2-06", "2-07", "2-08", "2-09", "2-10", "2-34", "2-78"}  # one dwelling by class definition


def load_parcels() -> list[dict]:
    """One row per PIN10 (the building's lot): Assessor units with provenance, areas, use group, polygon. Index PIN14s -> PIN10."""
    chars = json.loads((CACHE / "assessor_chars.json").read_text())
    multi: dict[str, tuple] = {}
    owner: dict[str, str] = {}  # pin -> the key PIN whose (newest) row claims it
    rows = [r for r in json.loads((CACHE / "assessor_units_multi.json").read_text())]
    rows.sort(key=lambda r: (r.get("year") or "0"))
    for r in rows:
        # dwellings only: the Commercial Valuation's units also count hotel rooms, nursing-home beds and dorm beds
        kind = (r.get("property_type_use") or "").lower()
        if not (str(r.get("class_es") or "").startswith("3") or any(w in kind for w in ("multifamily", "apartment", "residential", "condo"))
                or kind in ("market", "")):
            continue
        if any(w in kind for w in ("hotel", "motel", "nursing", "health", "student", "dorm")):
            continue
        try:
            u = float(r.get("tot_units") or 0) or sum(float(r.get(k) or 0) for k in ("studiounits", "_1brunits", "_2brunits", "_3brunits", "_4brunits"))
        except ValueError:
            continue
        if u <= 0:
            continue
        key = r["keypin"].replace("-", "")
        pins = [p.replace("-", "").strip() for p in (r.get("pins") or r["keypin"]).split(",")]
        for p in pins:  # a newer row for the same building (even under a new key PIN) replaces the older one
            old = owner.get(p)
            if old and old != key:
                multi.pop(old, None)
        multi[key] = (u, float(r.get("yearbuilt") or 0) or None, pins, r["year"])
        for p in pins:
            owner[p] = key
    multi_member = {p for _, (_, _, pins, _) in multi.items() for p in pins}
    con = sqlite3.connect(f"file:{INDEX_DB}?mode=ro", uri=True)
    parcels: dict[str, dict] = {}
    for pin14, lat, lon, attrs in con.execute("select pin,lat,lon,attrs from parcels"):
        a = json.loads(attrs)
        p14 = pin14.replace("-", "")
        p10 = p14[:10]
        lu = a.get("land_use_class") or "other"
        row = parcels.get(p10)
        if row is None:
            row = parcels[p10] = {"pin10": p10, "lat": lat, "lon": lon, "use": lu, "units": 0.0, "units_new": 0.0, "bldg_sqft": 0.0,
                                  "land_sqft": 0.0, "parking": bool(a.get("surface_parking")) or a.get("land_kind") == "parking",
                                  "sources": set(), "class": a.get("class")}
        if p14.endswith("0000") or row["land_sqft"] == 0:
            row["use"] = lu if p14.endswith("0000") or row["use"] == "other" else row["use"]
            row["class"] = a.get("class") or row["class"]
        row["land_sqft"] = max(row["land_sqft"], a.get("land_sqft") or 0.0)
        row["bldg_sqft"] = max(row["bldg_sqft"], a.get("bldg_sqft") or 0.0)
        row["parking"] = row["parking"] or bool(a.get("surface_parking")) or a.get("land_kind") == "parking"
        # --- Assessor units for this PIN14 ---
        units, src, yr = None, None, None
        if p14 in multi_member and p14 not in multi:
            units, src = 0.0, "multi_member"  # the complex's units sit on its key PIN
        elif p14 in multi:
            units, yr, _, _ = multi[p14]
            src = "commercial_valuation"
        elif a.get("class") == "2-99" and not p14.endswith("0000"):
            units, src = 1.0, "condo_unit"
        elif p14 in chars:
            u = _units_from_chars(chars[p14])
            if u is not None:
                units, src = float(u), "characteristics"
                try:
                    yr = float(chars[p14][3])
                except (TypeError, ValueError):
                    yr = None
        if units is None and a.get("class") in SINGLE_FAMILY_CLASSES:
            units, src = 1.0, "class_default"
        if units:
            row["units"] += units
            yr = yr or a.get("year_built")
            if yr and yr >= 2020:
                row["units_new"] += units
        if src:
            row["sources"].add(src)
    con.close()
    return list(parcels.values())


def attach_polygons(parcels: list[dict]) -> None:
    """Latest PTAXSIM polygon per PIN10 (lon/lat WKT)."""
    con = sqlite3.connect(f"file:{PTAX_DB}?mode=ro", uri=True)
    want = {p["pin10"]: p for p in parcels}
    best: dict[str, int] = {}
    for pin10, end_year, wkt in con.execute("select pin10, end_year, geometry from pin_geometry_raw"):
        if pin10 in want and end_year >= best.get(pin10, -1):
            g = shapely.from_wkt(wkt)
            if len(wkt) > 5000:  # a few outlines carry hundreds of thousands of vertices; ~1 m is far below what a share needs
                g = g.simplify(1e-5)
            best[pin10] = end_year
            want[pin10]["geom"] = g  # streamed: never holds the WKT text of the whole table
    con.close()
    for p in parcels:
        if "geom" not in p or p["geom"] is None or p["geom"].is_empty:
            p["geom"] = shapely.geometry.Point(p["lon"], p["lat"]).buffer(0.00002)  # ~2 m: a point stand-in, flagged
            p["geom_standin"] = True


def load_footprints() -> tuple[np.ndarray, np.ndarray]:
    con = sqlite3.connect(f"file:{SOURCES_DB}?mode=ro", uri=True)
    rows = con.execute("select area_sqft, wkb from footprints").fetchall()
    con.close()
    area = np.array([r[0] or 0.0 for r in rows])
    geoms = shapely.from_wkb([r[1] for r in rows])
    return area, shapely.centroid(geoms)


def build_tree(geoms):
    return STRtree(geoms)


def city_cell_area_km2(cell: str, city) -> float:
    g = transform(T3435.transform, cell_poly(cell).intersection(city))
    return g.area / SQFT_PER_KM2
