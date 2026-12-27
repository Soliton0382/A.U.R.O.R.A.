# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🔍 N196: a model checked before printing — invented shapes: a cube (nothing), a mushroom (overhang → supports from
the plate), a needle (small foot → brim), a floating block (supports everywhere), nested pieces (printed in place:
said, no fix), the author's saved settings against the choice; the brim reaches the slicer as its own key."""
import numpy as np
import pytest

from aurora import prt_precheck as P
from aurora import prt_slice


def box(x0, y0, z0, x1, y1, z1):
    v = np.array([[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
                  [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]], float)
    f = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5),
         (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]                     # outward normals, bottom facing down
    return v[np.array(f)]


def keys(tris, author=None, choice=None):
    return [f["key"] for f in P.findings(tris, author, choice or {})[1]]


def test_a_cube_needs_nothing():
    facts, found = P.findings(box(0, 0, 0, 20, 20, 20), None, {})
    assert found == [] and facts["contact_mm2"] == 400.0 and facts["overhang_mm2"] == 0.0 and facts["parts"] == 1


def test_a_mushroom_wants_supports_from_the_plate_and_not_twice():
    cap_on_stem = np.concatenate([box(8, 8, 0, 12, 12, 10), box(0, 0, 10, 20, 20, 14)])
    # the two boxes share no vertex: the cap «floats» as a piece too; its underside is the overhang
    k = keys(cap_on_stem)
    assert "supports" in k
    found = P.findings(cap_on_stem, None, {})[1]
    assert next(f for f in found if f["key"] == "supports")["fix"] == {"overrides": {"supports": "plate"}}
    assert "supports" not in keys(cap_on_stem, choice={"overrides": {"supports": "plate"}})


def test_a_needle_wants_a_brim():
    assert keys(box(0, 0, 0, 3, 3, 40)) == ["brim"]
    assert keys(box(0, 0, 0, 3, 3, 40), choice={"overrides": {"brim": "on"}}) == []


def test_a_floating_piece_and_nested_pieces():
    floating = np.concatenate([box(0, 0, 0, 20, 20, 5), box(30, 30, 10, 40, 40, 15)])
    assert "floating" in keys(floating)
    # a bar turned 45° beside a block: their boxes overlap, the bodies do not touch — a joint's gap, printed in place
    c, r = np.cos(np.pi / 4), np.sin(np.pi / 4)
    bar = box(-15, -1, 0, 15, 1, 8) @ np.array([[c, -r, 0], [r, c, 0], [0, 0, 1]]) + np.array([14, 14, 0])
    found = {f["key"]: f for f in P.findings(np.concatenate([box(0, 0, 0, 10, 10, 10), bar]), None, {})[1]}
    assert found["in_place"]["fix"] is None


def test_the_author_s_settings_against_the_choice():
    found = {f["key"]: f for f in P.findings(box(0, 0, 0, 20, 20, 20), {"supports": "plate", "walls": 4, "nozzle_temp": 215},
                                            {"overrides": {"walls": 2}})[1]}
    assert found["author_supports"]["fix"] == {"overrides": {"supports": "plate"}}
    assert found["author_walls"]["fix"] == {"overrides": {"walls": 4}}
    assert found["author_temp"]["fix"] == {"nozzle_temp": 215}


def test_the_brim_reaches_the_slicer():
    assert prt_slice.values({"brim": "on"}) == {"brim_type": "outer_only"}
    assert prt_slice.values({"brim": "off"}) == {"brim_type": "no_brim"}
    with pytest.raises(prt_slice.Refused):
        prt_slice.values({"brim": "maybe"})


def test_bodies_sunk_into_each_other_are_one_solid():
    """A CAD file whose bodies were never merged: a peg sunk into a base, a lid sunk above it — not loose, not
    printed in place, and the faces hidden inside another body are no overhang."""
    peg_in_base = np.concatenate([box(0, 0, 0, 30, 30, 10), box(10, 10, 5, 20, 20, 25), box(-20, -20, 22, 50, 50, 26)])
    facts, found = P.findings(peg_in_base, None, {})
    keys_ = [f["key"] for f in found]
    assert "floating" not in keys_ and "in_place" not in keys_ and facts["floating"] == 0
    assert facts["overhang_mm2"] == 4900.0            # the lid's underside stays, the peg's foot inside the base
                                                      # is gone (each triangle judged by its centre)


def test_inside_by_a_ray():
    cube = box(0, 0, 0, 10, 10, 10)
    assert P.inside(np.array([[5.0, 5.0, 5.0], [15.0, 5.0, 5.0], [5.0, 5.0, 12.0]]), cube).tolist() == [True, False, False]


def test_many_loose_pieces_are_counted_without_a_mask_each():
    # C1162: 5 000 loose triangles (a mask each would be 5 000 × 5 000 bytes): past MOST_PARTS, no pieces at all
    from aurora import prt_precheck as P
    rng = np.random.default_rng(7)
    assert P._parts(rng.random((5000, 3, 3)) * 100) is None
    f, _ = P.findings(rng.random((5000, 3, 3)) * 100, None, {})
    assert "parts" not in f
