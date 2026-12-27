# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🖼️ N191: an invented picture (half black, half white) made into a lithophane — the dark half thick, the light half
thin, a frame at full thickness, a closed solid (every edge shared by two triangles), the limits refused."""
import io
import struct

import numpy as np
import pytest
from PIL import Image

from aurora import prt_lithophane as L


def png(w=200, h=100):
    a = np.zeros((h, w), np.uint8)
    a[:, w // 2:] = 255                                       # left black, right white
    b = io.BytesIO()
    Image.fromarray(a, "L").save(b, "PNG")
    return b.getvalue()


def tris_of(stl: bytes) -> np.ndarray:
    n = struct.unpack("<I", stl[80:84])[0]
    rec = np.frombuffer(stl[84:], dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")], count=n)
    return rec["v"].astype(np.float64)


def test_dark_thick_light_thin_inside_a_frame():
    stl, facts = L.stl(png(), width_mm=60, thin_mm=0.8, thick_mm=3.0, frame_mm=3.0)
    t = tris_of(stl)
    assert facts["width_mm"] == 60 and abs(facts["height_mm"] - 30) < 0.5 and facts["triangles"] == len(t)
    top = t[(t[:, :, 2] > 0).all(axis=1)]
    zs = top[:, :, 2]
    assert abs(zs.max() - 3.0) < 1e-3 and abs(zs.min() - 0.8) < 0.05
    mid_y = (top[:, :, 1].mean(axis=1) > 10) & (top[:, :, 1].mean(axis=1) < 20)
    left = top[mid_y & (top[:, :, 0].max(axis=1) < 20)]
    right = top[mid_y & (top[:, :, 0].min(axis=1) > 35) & (top[:, :, 0].max(axis=1) < 55)]
    assert left[:, :, 2].mean() > 2.9 and right[:, :, 2].mean() < 0.9


def test_a_closed_solid():
    t = tris_of(L.stl(png(40, 20), width_mm=20)[0])
    edges = {}
    for tri in np.round(t, 4):
        for a, b in ((0, 1), (1, 2), (2, 0)):
            k = tuple(sorted((tuple(tri[a]), tuple(tri[b]))))
            edges[k] = edges.get(k, 0) + 1
    assert set(edges.values()) == {2}


@pytest.mark.parametrize("kw", [{"width_mm": 5}, {"thin_mm": 3, "thick_mm": 2}, {"frame_mm": 50}])
def test_limits(kw):
    with pytest.raises(L.Invalid):
        L.stl(png(), **kw)


def test_not_an_image():
    with pytest.raises(L.Invalid):
        L.stl(b"not a picture at all")


def test_a_huge_or_stretched_picture_is_refused_before_decoding(monkeypatch):
    # C1162: 8 × 1 000 000 px is a few KB of PNG and would have asked for gigabytes once resized
    long = io.BytesIO()
    Image.new("L", (8, 40), 128).save(long, "PNG")
    with pytest.raises(L.Invalid, match="longer than wide"):
        L.stl(long.getvalue())
    monkeypatch.setattr(L, "MOST_PIXELS", 100)            # the header's size is checked, nothing decoded
    big = io.BytesIO()
    Image.new("L", (20, 20), 128).save(big, "PNG")
    with pytest.raises(L.Invalid, match="million pixels"):
        L.stl(big.getvalue())
