"""Crime patterns step 0.4 (Item 182): block-footprint weights, grids, provisional bands. Hermetic, no I/O."""

import numpy as np
import pytest

from backend.crime_patterns import footprints as fp


def test_weights_are_shares_of_published_points():
    f = fp.build_footprints(["B"] * 10, ["a"] * 7 + ["b"] * 3)
    assert fp.block_weights(f["B"]) == {"a": 0.7, "b": 0.3}


def test_thin_block_has_no_weights():
    f = fp.build_footprints(["B"] * 4, ["a", "a", "b", "b"])
    assert fp.block_weights(f["B"]) is None


def test_footprint_counts_preserve_mass_and_use_own_point_when_thin():
    blocks = ["B"] * 10 + ["T"] * 2
    cells = ["a"] * 6 + ["b"] * 4 + ["c", "d"]
    f = fp.build_footprints(blocks, cells)
    out = fp.footprint_counts(blocks, cells, f)
    assert sum(out.values()) == pytest.approx(12)
    assert out["a"] == pytest.approx(6) and out["b"] == pytest.approx(4)
    assert out["c"] == 1 and out["d"] == 1  # thin block keeps each incident's own cell


def test_footprint_weights_move_an_edge_incident():
    # one incident published just across an edge counts mostly where the block's points are
    blocks = ["B"] * 6
    cells = ["a"] * 5 + ["b"]
    f = fp.build_footprints(blocks, cells)
    raw = fp.raw_counts(cells)
    out = fp.footprint_counts(blocks, cells, f)
    assert raw == {"a": 5, "b": 1}
    assert out["b"] == pytest.approx(1.0) and out["a"] == pytest.approx(5.0)  # whole-block share equals its points here
    # a lone incident on that block is spread by the footprint, not by its own point
    one = fp.footprint_counts(["B"], ["b"], f)
    assert one["a"] == pytest.approx(5 / 6) and one["b"] == pytest.approx(1 / 6)


def test_square_grid_cell_size_and_offset():
    side = fp.square_side_m(8)
    assert side == pytest.approx(858.7, abs=1)
    lat, lon = np.array([41.84]), np.array([-87.65])
    x, y = fp.project_m(lat, lon)
    lat2, lon2 = fp.unproject_m(x + side * 1.01, y)
    assert fp.square_cells(lat, lon, 8)[0] != fp.square_cells(lat2, lon2, 8)[0]
    # a half-cell shift changes the cell of a point at the unshifted cell's far side
    la, lo = fp.unproject_m(np.array([0.0]), np.array([0.0]))
    base = fp.square_cells(la, lo, 9)[0]
    shifted = fp.square_cells(la, lo, 9, (0.5, 0.5))[0]
    assert base == (0, 0) and shifted == (-1, -1)


def test_projection_round_trip():
    lat, lon = np.array([41.9, 41.7]), np.array([-87.7, -87.55])
    assert np.allclose(fp.unproject_m(*fp.project_m(lat, lon)), (lat, lon))


def test_h3_cells_resolution():
    pytest.importorskip("h3")
    a = fp.h3_cells([41.88], [-87.63], 7)[0]
    b = fp.h3_cells([41.88], [-87.63], 9)[0]
    assert a != b and len(a) == len(b) == 15


def test_bands_and_agreement():
    cuts = fp.band_cutpoints([0, 1, 2, 3, 4, 5, 6, 7, 8])
    assert fp.band_of(0, cuts) == 0 and fp.band_of(8, cuts) == 2
    assert fp.band_of(cuts[0], cuts) == 0  # on a cut-point stays lower
    assert fp.agreement([0, 1, 2, 2], [0, 1, 1, 2]) == 0.75
