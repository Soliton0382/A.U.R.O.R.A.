# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🖨️ Slicer presets built by Aurora from the slicer's own published profile sources (N180; owner, 4 Dec: «non puoi
modificare tu il profilo…»). The presets the slicer's wizard saved for the owner were wrong: the 0.6 mm nozzle's
processes (line width 0.62) filed under the 0.4 mm machine — a G-code sliced with them looked fine and was not.
So Aurora does not rely on what a wizard saved: it reads the vendor's JSON sources of a known slicer version
(sys/runtime/<slicer>/profiles-src/<version>/<vendor>/), follows each preset's `inherits` chain to a complete preset,
keeps those meant for the printer and nozzle (`compatible_printers`), and checks each process against the nozzle
before writing it: a preset that does not fit its nozzle is never written.

    python -m aurora.prt_profiles <vendor dir> "<printer>" <out dir>
The out dir gets <nozzle>/machine.json, <nozzle>/process/*.json, <nozzle>/filament/*.json and index.json.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

LINE_KEYS = ("line_width", "outer_wall_line_width", "inner_wall_line_width", "top_surface_line_width",
             "sparse_infill_line_width", "internal_solid_infill_line_width", "support_line_width",
             "initial_layer_line_width")
LINE_MIN, LINE_MAX = 0.85, 1.35          # times the nozzle; measured 4 Dec on the vendor's 21 processes: 1.025–1.25
FIRST_MAX = 1.6                          # the first layer's line may be wider (measured: up to 1.5); the wizard's
                                         # wrong preset had 0.62 on a 0.4 nozzle (1.55) as its every line
LAYER_MAX = 0.8                          # a layer higher than 80 % of the nozzle is not printable


class ProfileError(ValueError):
    pass


def index(vendor: Path) -> dict[str, dict]:
    """Every preset of the vendor's tree by its name (the names are unique in the sources; a duplicate is refused)."""
    out: dict[str, dict] = {}
    for f in sorted(vendor.rglob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise ProfileError(f"{f.name}: not JSON ({e})") from None
        name = d.get("name") if isinstance(d, dict) else None
        if not name:
            continue
        if name in out:
            raise ProfileError(f"two presets named {name!r}")
        out[name] = d
    return out


def resolve(name: str, idx: dict[str, dict], seen: tuple[str, ...] = ()) -> dict:
    """The preset `name` with its parents merged under it (the child's keys win); no `inherits` left."""
    if name in seen:
        raise ProfileError(f"inherits loop: {' → '.join(seen + (name,))}")
    if name not in idx:
        raise ProfileError(f"{name!r} not in the sources" + (f" (parent of {seen[-1]!r})" if seen else ""))
    d = dict(idx[name])
    parent = d.pop("inherits", "") or ""
    base = resolve(parent, idx, seen + (name,)) if parent else {}
    return {**base, **d}


def _num(v) -> float | None:
    v = v[0] if isinstance(v, list) and v else v
    try:
        s = str(v).strip()
        return None if s.endswith("%") or not s else float(s)
    except ValueError:
        return None


def check_process(proc: dict, nozzle: float) -> list[str]:
    """What does not fit the nozzle in a process (empty: it fits). Widths given in % are the slicer's own and pass."""
    bad = []
    for k in LINE_KEYS:
        w = _num(proc.get(k))
        top = FIRST_MAX if k == "initial_layer_line_width" else LINE_MAX
        if w and not LINE_MIN * nozzle <= w <= top * nozzle:
            bad.append(f"{k} {w} mm for a {nozzle} mm nozzle")
    h = _num(proc.get("layer_height"))
    if h and h > LAYER_MAX * nozzle:
        bad.append(f"layer_height {h} mm for a {nozzle} mm nozzle")
    return bad


def build(vendor: Path, printer: str, out: Path) -> dict:
    """The printer's complete presets per nozzle, checked, written under `out`; the index of what was written."""
    idx = index(vendor)
    machines = {n: d for n, d in idx.items() if d.get("type") == "machine" and str(d.get("instantiation")) == "true"
                and n.startswith(printer + " ") and n.endswith(" nozzle")}
    if not machines:
        raise ProfileError(f"no machine preset for {printer!r}")
    report = {"printer": printer, "nozzles": {}}
    for mname in sorted(machines):
        m = resolve(mname, idx)
        nozzle = _num(m.get("nozzle_diameter"))
        if not nozzle:
            raise ProfileError(f"{mname}: no nozzle_diameter")
        tag = f"{nozzle:g}"
        d = out / tag
        (d / "process").mkdir(parents=True, exist_ok=True)
        (d / "filament").mkdir(parents=True, exist_ok=True)
        (d / "machine.json").write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
        row = {"machine": mname, "nozzle": nozzle, "process": [], "filament": [], "refused": []}
        for n, p in sorted(idx.items()):
            if str(p.get("instantiation")) != "true" or p.get("type") not in ("process", "filament"):
                continue
            full = resolve(n, idx)                         # compatible_printers is often the parent's
            if mname not in (full.get("compatible_printers") or []):
                continue
            kind = full.get("type")
            if kind == "process":
                if m.get("default_bed_type") and not full.get("curr_bed_type"):   # the printer's own plate, not the
                    full["curr_bed_type"] = m["default_bed_type"]              # slicer's «Cool Plate» (PETG refused)
                why = check_process(full, nozzle)
                if why:
                    row["refused"].append({"name": n, "why": why})
                    continue
            if kind in ("process", "filament"):
                (d / kind / f"{n}.json").write_text(json.dumps(full, ensure_ascii=False, indent=1), encoding="utf-8")
                row[kind].append(n)
        report["nozzles"][tag] = row
    (out / "index.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return report


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    r = build(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]))
    for tag, row in r["nozzles"].items():
        print(f"{tag} mm: {len(row['process'])} processes, {len(row['filament'])} filaments, refused {len(row['refused'])}")
