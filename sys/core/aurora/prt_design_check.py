# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""📏 Aurora's own checks of a designed part on its mesh (ROADMAP N189: C1149 in F1, the measures in F2).

The designer ends its OpenSCAD file with what Aurora must find in the printed geometry, numbers only:

    // CHECK size X Y Z               the overall size in mm, as placed to print (always)
    // CHECK hole D AXIS X Y Z        a through hole of diameter D along AXIS, its centre line through (X Y Z):
                                      free of material along the axis AND its diameter measured (F2: the narrowest
                                      circle around the centre, 32 directions) within 0.3 mm (5 %)
    // CHECK slot W L AXIS X Y Z      a through slot closed on every side, W × L across the axis (either way round),
                                      free along the axis and its width and length measured through the centre
    // CHECK pocket DEPTH X Y         a blind pocket open at the top: at (X Y) the first material from above lies
                                      DEPTH below the part's top, and there is material under it

    checks(code)          the CHECK lines read: [{kind, …}]
    verify(stl, code)     each one against the mesh: [{what, ok, said}]

A ray along an axis is a point of the mesh projected on the plane across it: covered by a projected triangle = it
meets material. Only numpy; a part of a few thousand triangles takes milliseconds.
"""
from __future__ import annotations

import re
from pathlib import Path

NUM = r"(-?\d+(?:\.\d+)?)"
CHECK_SIZE = re.compile(rf"^\s*//\s*CHECK\s+size\s+{NUM}\s+{NUM}\s+{NUM}\s*$", re.M | re.I)
CHECK_HOLE = re.compile(rf"^\s*//\s*CHECK\s+hole\s+{NUM}\s+([xyz])\s+{NUM}\s+{NUM}\s+{NUM}\s*$", re.M | re.I)
CHECK_SLOT = re.compile(rf"^\s*//\s*CHECK\s+slot\s+{NUM}\s+{NUM}\s+([xyz])\s+{NUM}\s+{NUM}\s+{NUM}\s*$", re.M | re.I)
CHECK_POCKET = re.compile(rf"^\s*//\s*CHECK\s+pocket\s+{NUM}\s+{NUM}\s+{NUM}\s*$", re.M | re.I)
SIZE_TOL = 0.6                          # mm, or 2 % of the side when larger
FIT_TOL = 0.3                           # mm on a hole's diameter, a slot's sides, a pocket's depth; or 5 %
MOST_CHECKS = 40
DIRECTIONS = 32                         # around a hole's centre (a 64-sided circle: on its corners)
STEPS = 14                              # halvings of the search: 1/16384 of its span


def _tol(v: float) -> float:
    return max(FIT_TOL, 0.05 * abs(v))


def _across(axis: str, p: list[float]) -> list[float]:
    ax = "xyz".index(axis)
    return [v for i, v in enumerate(p) if i != ax]


def checks(code: str) -> list[dict]:
    """The CHECK lines the designer wrote. The centre given in 3-D (C1149: «the other two axes» was read wrong 2 tries
    out of 3); the two across the axis kept."""
    code = str(code or "")
    out: list[dict] = [{"kind": "size", "mm": [float(m.group(i)) for i in (1, 2, 3)]}
                       for m in CHECK_SIZE.finditer(code)][:1]
    found: list[tuple[int, dict]] = []                       # in the file's order
    for m in CHECK_HOLE.finditer(code):
        ax = m.group(2).lower()
        found.append((m.start(), {"kind": "hole", "d": float(m.group(1)), "axis": ax,
                                  "at": _across(ax, [float(m.group(i)) for i in (3, 4, 5)])}))
    for m in CHECK_SLOT.finditer(code):
        ax = m.group(3).lower()
        found.append((m.start(), {"kind": "slot", "w": float(m.group(1)), "l": float(m.group(2)), "axis": ax,
                                  "at": _across(ax, [float(m.group(i)) for i in (4, 5, 6)])}))
    for m in CHECK_POCKET.finditer(code):
        found.append((m.start(), {"kind": "pocket", "depth": float(m.group(1)), "axis": "z",
                                  "at": [float(m.group(2)), float(m.group(3))]}))
    out += [c for _, c in sorted(found, key=lambda x: x[0])]
    return out[:MOST_CHECKS + 1]


class _Plane:
    """The mesh seen along one axis: its triangles projected on the plane across it (the edge-on ones dropped)."""

    def __init__(self, tris, axis: str):
        import numpy as np
        ax = "xyz".index(axis)
        self.u, self.v = [i for i in range(3) if i != ax]
        t2 = tris[:, :, [self.u, self.v]]
        a, b, c = t2[:, 0], t2[:, 1], t2[:, 2]
        area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
        keep = np.abs(area) > 1e-9
        self.t2, self.area, self.h = t2[keep], area[keep], tris[keep][:, :, ax]
        self.lo, self.hi = self.t2.min(1), self.t2.max(1)

    def near(self, centre, reach: float) -> "_Plane":
        """Only the triangles within `reach` of the centre (the search below stays fast on a large part)."""
        import numpy as np
        c = np.asarray(centre, float)
        m = ((self.lo <= c + reach) & (self.hi >= c - reach)).all(1)
        out = object.__new__(_Plane)
        out.u, out.v, out.t2, out.area, out.h = self.u, self.v, self.t2[m], self.area[m], self.h[m]
        out.lo, out.hi = self.lo[m], self.hi[m]
        return out

    def _weights(self, p):
        a, b, c = self.t2[:, 0], self.t2[:, 1], self.t2[:, 2]
        w1 = ((b[:, 0] - p[0]) * (c[:, 1] - p[1]) - (b[:, 1] - p[1]) * (c[:, 0] - p[0])) / self.area
        w2 = ((c[:, 0] - p[0]) * (a[:, 1] - p[1]) - (c[:, 1] - p[1]) * (a[:, 0] - p[0])) / self.area
        return w1, w2

    def covered(self, pts) -> "np.ndarray":
        """For each 2-D point: does a ray along the axis meet material."""
        import numpy as np
        out = []
        for p in pts:
            w1, w2 = self._weights(p)
            out.append(bool(((w1 >= 0) & (w2 >= 0) & (w1 + w2 <= 1)).any()))
        return np.array(out, dtype=bool)

    def heights(self, p) -> list[float]:
        """Where a ray along the axis through the 2-D point `p` crosses the surface (the axis' coordinate)."""
        w1, w2 = self._weights(p)
        inside = (w1 >= 0) & (w2 >= 0) & (w1 + w2 <= 1)
        h = self.h[inside]
        w1, w2 = w1[inside], w2[inside]
        return sorted(float(x) for x in w1 * h[:, 0] + w2 * h[:, 1] + (1 - w1 - w2) * h[:, 2])

    def free_reach(self, centre, dirs, most: float) -> "np.ndarray":
        """For each unit direction: how far from `centre` the rays stay free (searched up to `most`; `most` when free
        all the way). The centre itself must be free."""
        import numpy as np
        c, dirs = np.asarray(centre, float), np.asarray(dirs, float)
        lo, hi = np.zeros(len(dirs)), np.full(len(dirs), float(most))
        free_end = ~self.covered(c + dirs * most)
        for _ in range(STEPS):
            mid = (lo + hi) / 2
            hit = self.covered(c + dirs * mid[:, None])
            hi = np.where(hit, mid, hi)
            lo = np.where(hit, lo, mid)
        return np.where(free_end, most, lo)


def _inside(lo, hi, plane: _Plane, at, half_u: float, half_v: float) -> bool:
    return lo[plane.u] + half_u <= at[0] <= hi[plane.u] - half_u and lo[plane.v] + half_v <= at[1] <= hi[plane.v] - half_v


def _hole(c: dict, plane: _Plane, lo, hi) -> dict:
    import numpy as np
    names = "xyz"
    what = f"hole ⌀{c['d']:g} along {c['axis']} at {names[plane.u]} {c['at'][0]:g}, {names[plane.v]} {c['at'][1]:g}"
    r = c["d"] / 2
    if not _inside(lo, hi, plane, c["at"], r, r):
        return {"what": what, "ok": False, "said": "outside the part"}
    near = plane.near(c["at"], r + max(1.0, 0.2 * c["d"]))
    ring = 0.3 * c["d"]                                        # the centre and four points around it (F1)
    pts = np.array([c["at"]] + [[c["at"][0] + dx * ring, c["at"][1] + dy * ring]
                                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))])
    hit = near.covered(pts)
    if hit.any():
        return {"what": what, "ok": False, "said": f"material at {int(hit.sum())} of 5 points: not a hole"}
    # F2: the diameter — the narrowest free reach around the centre (a polygon with few sides is narrower than D)
    ang = np.arange(DIRECTIONS) * 2 * np.pi / DIRECTIONS
    most = r + max(0.5, 0.1 * c["d"])
    reach = near.free_reach(c["at"], np.c_[np.cos(ang), np.sin(ang)], most)
    if reach.min() >= most:
        return {"what": what, "ok": False, "said": f"open all round past ⌀{2 * most:.1f}: wider than said, or not "
                                                   "closed by material"}
    d = 2 * float(reach.min())
    ok = abs(d - c["d"]) <= _tol(c["d"])
    return {"what": what, "ok": ok, "said": f"through, ⌀{d:.2f} measured" + ("" if ok else f" for {c['d']:g}"),
            "measured": round(d, 2)}


def _slot(c: dict, plane: _Plane, lo, hi) -> dict:
    import numpy as np
    names = "xyz"
    what = (f"slot {c['w']:g} × {c['l']:g} along {c['axis']} at {names[plane.u]} {c['at'][0]:g}, "
            f"{names[plane.v]} {c['at'][1]:g}")
    small = min(c["w"], c["l"]) / 2
    if not _inside(lo, hi, plane, c["at"], small, small):
        return {"what": what, "ok": False, "said": "outside the part"}
    big = max(c["w"], c["l"])
    near = plane.near(c["at"], big / 2 + max(1.0, 0.2 * big))
    if near.covered([c["at"]]).any():
        return {"what": what, "ok": False, "said": "material at its centre: not a slot"}
    most = big / 2 + max(0.5, 0.1 * big)
    r = near.free_reach(c["at"], [[1, 0], [-1, 0], [0, 1], [0, -1]], most)
    if (r >= most).any():
        return {"what": what, "ok": False, "said": "open on a side: a slot must be closed all round (a notch is not "
                                                   "checked)"}
    mu, mv = float(r[0] + r[1]), float(r[2] + r[3])            # across u and across v, through the centre
    fits = [(a, b) for a, b in ((c["w"], c["l"]), (c["l"], c["w"]))
            if abs(mu - a) <= _tol(a) and abs(mv - b) <= _tol(b)]
    said = f"through, {mu:.2f} ({names[plane.u]}) × {mv:.2f} ({names[plane.v]}) measured"
    return {"what": what, "ok": bool(fits), "said": said + ("" if fits else f" for {c['w']:g} × {c['l']:g}"),
            "measured": [round(mu, 2), round(mv, 2)]}


def _pocket(c: dict, plane: _Plane, lo, hi) -> dict:
    what = f"pocket {c['depth']:g} mm deep at x {c['at'][0]:g}, y {c['at'][1]:g}"
    if not _inside(lo, hi, plane, c["at"], 0, 0):
        return {"what": what, "ok": False, "said": "outside the part"}
    hs = plane.near(c["at"], 0.01).heights(c["at"])
    if not hs:
        return {"what": what, "ok": False, "said": "no material under it: a through opening, not a pocket"}
    depth = float(hi[2] - max(hs))
    ok = abs(depth - c["depth"]) <= _tol(c["depth"])
    return {"what": what, "ok": ok, "said": f"{depth:.2f} mm deep measured" + ("" if ok else f" for {c['depth']:g}"),
            "measured": round(depth, 2)}


def verify(stl: Path, code: str) -> list[dict]:
    """Each CHECK against the mesh: {what, ok, said[, measured]}. No size line: one failed check (the designer must
    say it)."""
    import numpy as np
    from . import prt_thumb
    tris = prt_thumb.triangles(stl).astype(np.float64)
    lo, hi = tris.reshape(-1, 3).min(0), tris.reshape(-1, 3).max(0)
    size = hi - lo
    found = checks(code)
    out, planes = [], {}
    if not any(c["kind"] == "size" for c in found):
        out.append({"what": "size", "ok": False, "said": "no «// CHECK size X Y Z» line"})
    for c in found:
        if c["kind"] == "size":
            bad = [f"{'xyz'[i]} {size[i]:.1f} for {c['mm'][i]:g}" for i in range(3)
                   if abs(size[i] - c["mm"][i]) > max(SIZE_TOL, 0.02 * c["mm"][i])]
            out.append({"what": f"size {' × '.join(f'{v:g}' for v in c['mm'])} mm", "ok": not bad,
                        "said": "; ".join(bad) or f"{' × '.join(f'{v:.1f}' for v in size)} mm"})
            continue
        if c["axis"] not in planes:
            planes[c["axis"]] = _Plane(tris, c["axis"])
        out.append({"hole": _hole, "slot": _slot, "pocket": _pocket}[c["kind"]](c, planes[c["axis"]], lo, hi))
    return out
