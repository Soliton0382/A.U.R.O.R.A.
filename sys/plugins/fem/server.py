# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🧮 Finite elements for Aurora's projects (N155; owner, 26 Nov: FEniCS «integriamolo in aurora senza passare dal
sistema»). Ready-made, so that a local model need not write dolfinx code: −∇·(k ∇u) = f on a rectangle, disk, annulus
or box, solved twice (the mesh asked and one twice as fine), every number given with the change between the two — the
run's own error estimate (law 1: no number without how far it can be trusted).

The solver (fem_solve.py) runs on FEniCSx's own Python (sys/runtime/fenicsx, installed by sys_fem_install.sh), on the
CPU, inside this plugin's cage (no network; writable only the projects). Everything goes into
<project>/fem/<name>/: problem.json, results.json, field.svg (2-D), solution.pvd/.vtu (ParaView), report.md.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from pathlib import Path

from aurora import sys_config
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

import fem_spec
import fem_svg

cfg = sys_config.get()
BASE = cfg.path("AURORA_PROJECTS_DIR")
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
_ENV = ROOT / "sys" / "runtime" / "fenicsx" / "env"
PYTHON = next((p for p in (_ENV / "bin" / "python", _ENV / "python.exe") if p.is_file()), _ENV / "bin" / "python")
TIMEOUT_S = 300
server = MCPServer("fem", version="1.0")
NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")


def _folder(project: str, name: str) -> Path:
    if not NAME.fullmatch(project or "") or not NAME.fullmatch(name or ""):
        raise ToolError("project and problem names: lowercase letters, digits, . _ - (max 64)")
    p = BASE / project
    if not p.is_dir():
        raise ToolError(f"no project {project}: create it first (projects.project_create)")
    return p / "fem" / name


def _run(folder: Path) -> dict:
    if not PYTHON.is_file():
        raise ToolError("FEniCSx is not installed: bash sys/core/script/sys_fem_install.sh (asked by install.sh)")
    env = {"PATH": "/usr/bin:/bin", "HOME": str(folder), "CUDA_VISIBLE_DEVICES": "", "OMP_NUM_THREADS": "2",
           "OPENBLAS_NUM_THREADS": "2", "XDG_CACHE_HOME": str(folder / ".cache")}   # the JIT's cache, in the cage
    try:
        p = subprocess.run([str(PYTHON), "-I", str(HERE / "fem_solve.py"), str(folder)], env=env, cwd=folder,
                           capture_output=True, text=True, timeout=TIMEOUT_S, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise ToolError(f"stopped after {TIMEOUT_S} s: a coarser mesh (n) or a lower degree") from None
    if p.returncode != 0:
        tail = "\n".join((p.stderr or p.stdout or "").strip().splitlines()[-6:])
        raise ToolError(f"FEniCSx failed (exit {p.returncode}):\n{tail}")
    return json.loads((folder / "results.json").read_text(encoding="utf-8"))


def _fmt(v) -> str:
    return "—" if v is None else f"{v:.6g}"


@server.tool()
def fem_solve(project: str, name: str, geometry: dict, boundary: dict, k: float = 1.0, f: float | str = 0.0,
              degree: int = 2, n: int = 16, probes: list[list[float]] | None = None, unit: str = "",
              title: str = "") -> str:
    """Solve −∇·(k ∇u) = f with finite elements (FEniCSx), twice: on n divisions per side and on 2n; every number
    comes with its change between the two meshes (the error estimate: report it, and refine when it is large).
    One equation, many physics — say which in the title:
      electrostatics: u = potential V, k = permittivity ε (F/m), f = charge density (C/m³), flux_out = charge;
      steady heat: u = temperature, k = conductivity (W/m·K), f = heat source (W/m³), flux_out = heat leaving (W, per
        metre of depth in 2-D);
      2-D magnetostatics: u = A_z, k = 1/μ (μ0 = 1.25663706e-6), f = current density J_z (A/m²); |B| = |∇u|, so
        max_grad is the largest |B| (T);
      diffusion, seepage, membranes: the same form.
    geometry: {"kind": "rectangle", "w", "h"} (corner at 0,0), {"kind": "disk", "r"} or {"kind": "annulus", "r",
    "r_in"} (centre at 0,0), {"kind": "box", "w", "h", "d"} (3-D). boundary: per side — rectangle left, right,
    bottom, top (box also front z=0, back z=d), disk outer, annulus outer and inner — {"value": v} (fixed),
    {"flux": q} (k ∇u·n = q enters) or {"insulated": true} (the default for a side not named); at least one
    value. f: a number or a formula of x, y, z (+ - * / ^, pi, sin, cos, exp, sqrt, log, tanh, abs). degree 1–3
    (2 is a good default); n: coarse divisions per side (2-D at most 64; 3-D 12 with degree 2). probes: points
    where u is read. Check a case with a known exact answer first when the result matters. Writes
    <project>/fem/<name>/: results.json, report.md, field.svg (2-D), solution.pvd (ParaView)."""
    out = _folder(project, name)
    try:
        spec = fem_spec.check(geometry, k, f, boundary, degree, n, probes)
    except fem_spec.SpecError as e:
        raise ToolError(str(e)) from None
    out.mkdir(parents=True, exist_ok=True)
    (out / "problem.json").write_text(json.dumps(spec, indent=1), encoding="utf-8")
    t0 = time.time()
    res = _run(out)
    rows = fem_spec.report(res)
    c, fn = res["coarse"], res["fine"]
    files = ["results.json", "report.md", "solution.pvd"]
    field = out / "field.json"
    if field.is_file():
        (out / "field.svg").write_text(fem_svg.draw(json.loads(field.read_text(encoding="utf-8")), title or name, unit),
                                       encoding="utf-8")
        os.remove(field)
        files.insert(1, "field.svg")
    lines = [f"| {q} | {_fmt(v)} | {_fmt(d)} |" for q, v, d in rows]
    md = (f"# {title or name}\n\n−∇·(k ∇u) = f, k = {spec['k']:g}, f = {spec['f']}, {spec['geometry']}, "
          f"P{spec['degree']}\n\nMeshes: {c['cells']} and {fn['cells']} cells ({c['dofs']} and {fn['dofs']} unknowns), "
          f"{time.time() - t0:.1f} s.\n\n| quantity | fine mesh | change from the coarse |\n|---|---|---|\n"
          + "\n".join(lines) + "\n")
    (out / "report.md").write_text(md, encoding="utf-8")
    return (f"Solved {name} in {time.time() - t0:.1f} s: {c['cells']} → {fn['cells']} cells, P{spec['degree']} "
            f"({out}: {', '.join(files)}).\nquantity | fine mesh | change from the coarse (error estimate)\n"
            + "\n".join(f"{q} | {_fmt(v)} | {_fmt(d)}" for q, v, d in rows))


if __name__ == "__main__":
    server.run()
