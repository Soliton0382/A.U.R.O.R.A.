# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""✂️ The fit test and the lightening of «Progetta da foto» (ROADMAP N189 F3; owner, 24 Dec: the cradle was printed
first as a thin slice to try the fit, then lightened after the slicer's grams and hours).

    slab(stl, axis, start, thick)        the OpenSCAD of a slice: the part cut between two planes across `axis`
                                         (`start` mm from its lowest point, `thick` mm), laid flat to print
    weigh(cfg, stl, out, …)              the slicer's grams and time for that STL with Aurora's presets (prt_slice,
                                         no network): {"weight_g", "time_s", "nozzle", "process", "filament"}
    lighter(weight, base_checks, pct)    the correction asked of the designer to make it lighter: the grams, the aim,
                                         and every CHECK of the version kept as it is (the fits must not move)

The slice's code is Aurora's own (not the model's): it reads the version's STL, copied beside it as source.stl, so it
is built with prt_design_scad.build(trusted=True) — in the same cage, which only sees that folder.
"""
from __future__ import annotations

import shutil
from pathlib import Path

AXES = ("x", "y", "z")
MIN_THICK, MAX_THICK = 0.4, 50.0        # mm of a fit slice
ROTATE = {"x": "[0, -90, 0]", "y": "[90, 0, 0]", "z": "[0, 0, 0]"}   # the axis brought onto z (laid flat)
SOURCE = "source.stl"


class Invalid(ValueError):
    """The slice or the weighing cannot be made as asked."""


def bounds(stl: Path):
    import numpy as np
    from . import prt_thumb
    t = prt_thumb.triangles(stl).reshape(-1, 3).astype(np.float64)
    return t.min(0), t.max(0)


def _rot(axis: str):
    """OpenSCAD's rotate(ROTATE[axis]) as a matrix: x → z for «x» (about y by -90°), y → z for «y» (about x by 90°)."""
    import numpy as np
    if axis == "x":
        return np.array([[0, 0, -1], [0, 1, 0], [1, 0, 0]], float)
    if axis == "y":
        return np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], float)
    return np.eye(3)


def slab(stl: Path, axis: str, start: float, thick: float, version: int) -> str:
    """The slice's OpenSCAD (it imports SOURCE from its own folder)."""
    import itertools
    import numpy as np
    axis = str(axis or "z").lower()
    if axis not in AXES:
        raise Invalid("axis: x, y or z")
    try:
        start, thick = float(start), float(thick)
    except (TypeError, ValueError):
        raise Invalid("start and thickness: numbers in mm") from None
    if not (MIN_THICK <= thick <= MAX_THICK):
        raise Invalid(f"thickness between {MIN_THICK:g} and {MAX_THICK:g} mm")
    lo, hi = bounds(stl)
    ax = AXES.index(axis)
    span = float(hi[ax] - lo[ax])
    if not (0 <= start < span):
        raise Invalid(f"start between 0 and {span:.1f} mm (the part's side along {axis})")
    a, b = lo.copy() - 1, hi.copy() + 1                       # the cutting box: the whole part across, the slab along
    a[ax], b[ax] = lo[ax] + start, min(lo[ax] + start + thick, hi[ax])
    corners = np.array(list(itertools.product(*zip(a, b))))
    low = (corners @ _rot(axis).T).min(0)                     # laid flat: its lowest corner to the origin's planes
    shift = [-low[0], -low[1], -low[2]]
    f = lambda v: ", ".join(f"{x:.4f}" for x in v)             # noqa: E731
    return (f"// Fit-test slice of v{version}: {axis} from {start:g} to {start + (b[ax] - a[ax]):g} mm "
            "(N189 F3, written by Aurora)\n"
            f"translate([{f(shift)}]) rotate({ROTATE[axis]}) intersection() {{\n"
            f"  import(\"{SOURCE}\", convexity = 10);\n"
            f"  translate([{f(a)}]) cube([{f(b - a)}]);\n"
            "}\n")


def _pick(names: list[str], *likes: str) -> str:
    for like in likes:
        for n in names:
            if like.lower() in n.lower():
                return n
    return names[len(names) // 2] if names else ""


def weigh(cfg, stl: Path, out: Path, nozzle: str = "", process: str = "", filament: str = "") -> dict:
    """The slicer's grams and time (Aurora's presets; the defaults: a 0.4 nozzle, a «Standard» process, a PLA)."""
    from . import prt_slice
    have = prt_slice.presets(cfg)
    if not have:
        raise Invalid("no slicer presets on this machine (the printers page sets them up)")
    nozzle = nozzle if nozzle in have else ("0.4" if "0.4" in have else sorted(have)[0])
    procs, fils = have[nozzle]["process"], have[nozzle]["filament"]
    process = process if process in procs else _pick(procs, "standard")
    filament = filament if filament in fils else _pick(fils, "PLA Basic", "PLA")
    if not process or not filament:
        raise Invalid(f"no process or filament preset for a {nozzle} mm nozzle")
    shutil.rmtree(out, ignore_errors=True)
    try:
        r = prt_slice.slice_models(cfg, [stl], nozzle, process, [filament], out=out)
    except (prt_slice.Refused, prt_slice.SliceError) as e:
        shutil.rmtree(out, ignore_errors=True)
        raise Invalid(f"the slicer: {e}") from None
    try:
        st = r["plates"][0]["stats"]
        return {"weight_g": st["weight_g"], "time_s": st["time_s"], "nozzle": nozzle, "process": process,
                "filament": filament}
    finally:
        shutil.rmtree(out, ignore_errors=True)


def hours(seconds: float) -> str:
    m = int(round(float(seconds or 0) / 60))
    return f"{m // 60} h {m % 60:02d} min" if m >= 60 else f"{m} min"


def lighter(weight: dict, base_checks: list[str], pct: int) -> str:
    """The designer's correction for a lighter part; the version's own CHECK lines kept word for word."""
    keep = "\n".join(base_checks) or "(no CHECK line)"
    return (f"Make the part LIGHTER: the slicer weighed it at {weight['weight_g']:g} g, {hours(weight['time_s'])} "
            f"({weight['process']}, {weight['filament']}); aim for about {int(pct)} % less material. Take material "
            "away where it carries no load (pockets from the top, ribs instead of solid blocks, thinner walls away from "
            "the holes and fits — never under 2 mm where screws or loads are), keep the outside size, every hole, slot "
            f"and fit exactly where and as they are, and keep these CHECK lines exactly (add one for each new pocket):\n"
            f"{keep}")
