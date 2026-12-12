"""Block-footprint incident weights and the cell grids they land on (crime patterns PRD §4b, decision Item 182).

Pure functions, no I/O. The City publishes every incident at a *shifted* point on its block, so the raw point can sit
on either side of a cell edge by chance. Instead of the incident's own point, an incident on block *b* adds weight
``w(b, c)`` to cell *c*: the share of *b*'s published points that fall in *c*. This uses only the City's own block label and
its own published points. It never estimates where on the block anything happened and never derives an address.
A block with fewer than ``MIN_FOOTPRINT_POINTS`` published points has no usable footprint: its incidents use their
own point.

Grids: H3 at res 7, 8, 9 and equal-area square grids (side = sqrt of H3's mean cell area at that res) shifted by
half a cell in x, y or both, since an H3 grid can't be shifted. Squares are cut in a local equirectangular projection
around Chicago (error across the city is well under 0.5% in length, far below the points' own shifting).
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Hashable, Iterable, Sequence

import numpy as np

MIN_FOOTPRINT_POINTS = 5
H3_RESOLUTIONS = (7, 8, 9)
# Mean H3 cell area in km^2 (h3geo.org table): the square grids use the same area.
H3_MEAN_AREA_KM2 = {7: 5.161293360, 8: 0.737327598, 9: 0.105332513}
# Four half-cell offsets of the alternative grid, as fractions of the cell side: unshifted, x, y, both.
GRID_OFFSETS = ((0.0, 0.0), (0.5, 0.0), (0.0, 0.5), (0.5, 0.5))

_LAT0 = 41.84  # Chicago
_M_PER_DEG_LAT = 111_194.9
_M_PER_DEG_LON = _M_PER_DEG_LAT * math.cos(math.radians(_LAT0))


def project_m(lat: np.ndarray, lon: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Local equirectangular projection to metres (x east, y north) about a fixed Chicago origin."""
    return (np.asarray(lon, float) + 87.65) * _M_PER_DEG_LON, (np.asarray(lat, float) - _LAT0) * _M_PER_DEG_LAT


def unproject_m(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    return _LAT0 + np.asarray(y, float) / _M_PER_DEG_LAT, np.asarray(x, float) / _M_PER_DEG_LON - 87.65


def square_side_m(h3_res: int) -> float:
    return math.sqrt(H3_MEAN_AREA_KM2[h3_res]) * 1000.0


def square_cells(lat: np.ndarray, lon: np.ndarray, h3_res: int, offset: tuple[float, float] = (0.0, 0.0)) -> list[tuple[int, int]]:
    """Cell of each point on the equal-area square grid for ``h3_res``, shifted by ``offset`` (fractions of a side)."""
    side = square_side_m(h3_res)
    x, y = project_m(lat, lon)
    ix = np.floor(x / side - offset[0]).astype(np.int64)
    iy = np.floor(y / side - offset[1]).astype(np.int64)
    return list(zip(ix.tolist(), iy.tolist(), strict=True))


def h3_cells(lat: Sequence[float], lon: Sequence[float], res: int) -> list[str]:
    import h3
    return [h3.latlng_to_cell(a, b, res) for a, b in zip(lat, lon, strict=True)]


def build_footprints(blocks: Iterable[str], cells: Iterable[Hashable]) -> dict[str, Counter]:
    """Per block label, how many of its published points fall in each cell (one entry per published point)."""
    fp: dict[str, Counter] = defaultdict(Counter)
    for b, c in zip(blocks, cells, strict=True):
        fp[b][c] += 1
    return dict(fp)


def block_weights(footprint: Counter) -> dict[Hashable, float] | None:
    """w(b, c) for one block, or None when it has too few published points (use the incident's own point)."""
    n = sum(footprint.values())
    if n < MIN_FOOTPRINT_POINTS:
        return None
    return {c: k / n for c, k in footprint.items()}


def raw_counts(cells: Iterable[Hashable]) -> dict[Hashable, float]:
    """Method 1: each incident counts once, in the cell of its own published point."""
    out: Counter = Counter()
    for c in cells:
        out[c] += 1
    return dict(out)


def footprint_counts(blocks: Iterable[str], own_cells: Iterable[Hashable], footprints: dict[str, Counter]) -> dict[Hashable, float]:
    """Methods 2/3: each incident spreads one unit over its block's cells by w(b, c); a thin block keeps its own cell.

    Total mass equals the number of incidents. ``footprints`` come from :func:`build_footprints` on the same grid.
    """
    n_by_block: Counter = Counter()
    thin: Counter = Counter()
    for b, c in zip(blocks, own_cells, strict=True):
        w = block_weights(footprints[b]) if b in footprints else None
        if w is None:
            thin[c] += 1
        else:
            n_by_block[b] += 1
    out: dict[Hashable, float] = defaultdict(float)
    for c, k in thin.items():
        out[c] += k
    for b, n in n_by_block.items():
        for c, w in block_weights(footprints[b]).items():  # type: ignore[union-attr]
            out[c] += n * w
    return dict(out)


# --- provisional bands (step 0.5 owns the final definition) -------------------------------------------------------
BAND_QUANTILES = (1 / 3, 2 / 3)


def band_cutpoints(values: Sequence[float], quantiles: Sequence[float] = BAND_QUANTILES) -> tuple[float, ...]:
    """Cut-points at the given quantiles of ``values`` (the exposed cells' counts under method 1)."""
    return tuple(float(q) for q in np.quantile(np.asarray(values, float), list(quantiles)))


def band_of(value: float, cuts: Sequence[float]) -> int:
    """0 = lower, ..., len(cuts) = higher. A value on a cut-point stays in the lower band."""
    return sum(value > c for c in cuts)


def agreement(a: Sequence[int], b: Sequence[int]) -> float:
    """Share of positions where two band lists agree."""
    if not a:
        return float("nan")
    return sum(x == y for x, y in zip(a, b, strict=True)) / len(a)
