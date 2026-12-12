"""Exposure rules for crime rates: dasymetric allocation steps and the suppression rule (PRD §4a, decision Item 182).

Pure functions, no I/O: the build (``eval/crime_exposure``) feeds them, the tests pin them.

**Allocation.** A block (or a tract) has a total (housing units, residents, jobs) and lands in H3 cells. A block wholly
inside one cell goes to that cell (method ``whole``). A split block is divided by the first weight source in the PRD's
order that has any weight at all: (1) Assessor units / commercial building area of the block's parcels, (2) footprint area
of buildings on residential (commercial) parcels, (3) residential (commercial) land-use area, (4) plain area, the
flagged fallback. A cell records the share of its denominator that came by each method; the share by step 4 is its
``fallback_share``.

**Suppression.** A rate is withheld, with the reasons, when the denominator can't be defended:
fallback share >= 25%, the band depends on the allocation, the denominator is under its floor, or the two sources that
measure the same thing disagree by > 30% and neither can be shown right.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np

METHODS = ("whole", "assessor", "footprint", "land_use", "area")  # PRD steps 1-4; "whole" needs no allocation
FALLBACK_METHOD = "area"

FALLBACK_SHARE_MAX = 0.25  # suppress at >= 25% of the denominator from plain area weighting
SOURCE_GAP_MAX = 0.30  # suppress where two sources of the same thing differ by more than 30%
# Floors confirmed against the data in Item 182; what each unit is: occupied housing units, distinct premises, households.
FLOORS = {"residential": 50, "commercial": 10, "vehicles": 50}


@dataclass(frozen=True)
class Allocation:
    method: str  # one of METHODS
    shares: dict[str, float]  # cell -> share of the block's total, sums to 1


def allocate(whole_cell: str | None, steps: Sequence[Mapping[str, float]]) -> Allocation | None:
    """Allocate one block. ``whole_cell`` is the cell that wholly contains it, else None.

    ``steps`` are the weight maps cell -> weight for PRD steps 1, 2, 3, 4 in that order (any may be empty). The first
    map with positive total weight wins; the last is plain area. None only when no cell has any weight."""
    if whole_cell is not None:
        return Allocation("whole", {whole_cell: 1.0})
    for method, weights in zip(METHODS[1:], steps, strict=False):
        pos = {c: w for c, w in weights.items() if w > 0}
        total = sum(pos.values())
        if total > 0:
            return Allocation(method, {c: w / total for c, w in pos.items()})
    return None


class CellLedger:
    """Accumulates, per cell, the mass of a denominator and where it came from."""

    def __init__(self) -> None:
        self.mass: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))

    def add(self, total: float, alloc: Allocation) -> None:
        for cell, share in alloc.shares.items():
            self.mass[cell][alloc.method] += total * share

    def add_direct(self, cell: str, amount: float, method: str = "point") -> None:
        self.mass[cell][method] += amount

    def value(self, cell: str) -> float:
        return float(sum(self.mass.get(cell, {}).values()))

    def fallback_share(self, cell: str) -> float:
        m = self.mass.get(cell)
        tot = sum(m.values()) if m else 0.0
        return (m.get(FALLBACK_METHOD, 0.0) / tot) if tot > 0 else 0.0

    def mix(self, cell: str) -> dict[str, float]:
        m = self.mass.get(cell)
        tot = sum(m.values()) if m else 0.0
        return {k: v / tot for k, v in m.items() if v > 0} if tot > 0 else {}


def source_gap(a: float, b: float) -> float:
    """Relative disagreement of two measures of the same thing: |a - b| / max(a, b); 0 when both are 0."""
    m = max(a, b)
    return abs(a - b) / m if m > 0 else 0.0


def rate_bands(values: Iterable[float | None], bands: int = 5) -> list[int | None]:
    """Quantile band 1..``bands`` of each value among the non-null ones (ties share the lower band); None stays None."""
    vals = list(values)
    idx = [i for i, v in enumerate(vals) if v is not None and np.isfinite(v)]
    out: list[int | None] = [None] * len(vals)
    if not idx:
        return out
    arr = np.array([vals[i] for i in idx], float)
    edges = np.quantile(arr, np.linspace(0, 1, bands + 1)[1:-1])
    for i, v in zip(idx, arr, strict=True):
        out[i] = int(np.searchsorted(edges, v, side="right")) + 1
    return out


@dataclass(frozen=True)
class Suppression:
    suppressed: bool
    reasons: tuple[str, ...] = ()


def suppress(*, denominator: float, floor: float, fallback_share: float, band_dasymetric: int | None, band_plain: int | None,
             source_gap_value: float | None = None, gap_resolved: bool = False) -> Suppression:
    """The PRD §4a suppression rule for one cell and one denominator.

    ``band_dasymetric`` / ``band_plain``: the cell's rate band under each allocation (None where that allocation leaves
    the denominator under the floor or zero). ``source_gap_value``: ``source_gap`` of the two sources, when two exist;
    ``gap_resolved``: one of them was shown right (e.g. the Assessor's excess is new construction the Census can't have)."""
    reasons: list[str] = []
    if denominator < floor:
        reasons.append("below_floor")
    if fallback_share >= FALLBACK_SHARE_MAX:
        reasons.append("fallback_share")
    if band_dasymetric != band_plain:
        reasons.append("band_depends_on_allocation")
    if source_gap_value is not None and source_gap_value > SOURCE_GAP_MAX and not gap_resolved:
        reasons.append("sources_disagree")
    return Suppression(bool(reasons), tuple(reasons))
