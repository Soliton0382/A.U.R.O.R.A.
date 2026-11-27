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
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from aurora import prj_safeio, sys_config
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
    if p.is_symlink():                                 # C777: a project that is a link to elsewhere is not written
        raise ToolError(f"{project} is a link, not a project folder")
    if not p.is_dir():
        raise ToolError(f"no project {project}: create it first (projects.project_create)")
    return p / "fem" / name


MEMORY_B = 6 * 1024 ** 3          # C777: the child's address space (the 3-D worst case allowed: M355)


def _limits():                    # run in the child before FEniCSx starts
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY_B, MEMORY_B))
    resource.setrlimit(resource.RLIMIT_CPU, (TIMEOUT_S * 3, TIMEOUT_S * 3))   # 2 threads + BLAS


def _run(spec: dict) -> tuple[dict, dict[str, bytes]]:
    """C777 (28 Nov, the audit: a .gmshrc planted in the problem's folder ran a shell — gmsh read $HOME/.gmshrc, and
    dolfinx/ffcx read their options and compiled modules from $HOME and the working folder): the solver runs in an
    empty folder of its own (the cage's private /tmp), as its HOME and cache; its results are read back from there."""
    if not PYTHON.is_file():
        raise ToolError("FEniCSx is not installed: bash sys/core/script/sys_fem_install.sh (asked by install.sh)")
    box = Path(tempfile.mkdtemp(prefix="aurora-fem-"))
    try:
        (box / "problem.json").write_text(json.dumps(spec), encoding="utf-8")
        env = {"PATH": "/usr/bin:/bin", "HOME": str(box), "CUDA_VISIBLE_DEVICES": "", "OMP_NUM_THREADS": "2",
               "OPENBLAS_NUM_THREADS": "2", "XDG_CACHE_HOME": str(box / ".cache"), "XDG_CONFIG_HOME": str(box / ".config")}
        try:
            p = subprocess.run([str(PYTHON), "-I", str(HERE / "fem_solve.py"), str(box)], env=env, cwd=box,
                               capture_output=True, text=True, timeout=TIMEOUT_S, stdin=subprocess.DEVNULL,
                               preexec_fn=_limits)
        except subprocess.TimeoutExpired:
            raise ToolError(f"stopped after {TIMEOUT_S} s: a coarser mesh (n) or a lower degree") from None
        if p.returncode != 0:
            tail = "\n".join((p.stderr or p.stdout or "").strip().splitlines()[-6:])
            raise ToolError(f"FEniCSx failed (exit {p.returncode}):\n{tail}")
        res = json.loads((box / "results.json").read_text(encoding="utf-8"))
        files = {f.name: f.read_bytes() for f in box.iterdir()
                 if f.is_file() and not f.is_symlink() and f.name not in ("problem.json",)
                 and f.suffix in (".json", ".pvd", ".vtu", ".pvtu") and f.stat().st_size < 200 * 1024 ** 2}
        return res, files
    finally:
        shutil.rmtree(box, ignore_errors=True)


def _put(project: str, name: str, file: str, data: bytes) -> None:
    """C777: into <project>/fem/<name>/ without following a link anywhere on the way (prj_safeio)."""
    try:
        prj_safeio.write_bytes(BASE / project, f"fem/{name}/{file}", data)
    except (ValueError, OSError) as e:
        raise ToolError(f"fem/{name}/{file} not written: {e}") from None


def _fmt(v) -> str:
    return "—" if v is None else f"{v:.6g}"


@server.tool()
def fem_solve(project: str, name: str, geometry: dict, boundary: dict, k: float = 1.0, f: float | str = 0.0,
              degree: int = 2, n: int = 16, probes: list | None = None, unit: str = "",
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
    title, unit = str(title or "")[:fem_spec.MAX_TEXT], str(unit or "")[:40]
    try:
        spec = fem_spec.check(geometry, k, f, boundary, degree, n, probes)
    except fem_spec.SpecError as e:
        raise ToolError(str(e)) from None
    t0 = time.time()
    res, made = _run(spec)
    rows = fem_spec.report(res)
    c, fn = res["coarse"], res["fine"]
    _put(project, name, "problem.json", json.dumps(spec, indent=1).encode())
    field = made.pop("field.json", None)
    for fname, data in made.items():
        _put(project, name, fname, data)
    files = ["results.json", "report.md", "solution.pvd"]
    if field:
        _put(project, name, "field.svg", fem_svg.draw(json.loads(field), title or name, unit).encode())
        files.insert(1, "field.svg")
    lines = [f"| {q} | {_fmt(v)} | {_fmt(d)} |" for q, v, d in rows]
    md = (f"# {title or name}\n\n−∇·(k ∇u) = f, k = {spec['k']:g}, f = {spec['f']}, {spec['geometry']}, "
          f"P{spec['degree']}\n\nMeshes: {c['cells']} and {fn['cells']} cells ({c['dofs']} and {fn['dofs']} unknowns), "
          f"{time.time() - t0:.1f} s.\n\n| quantity | fine mesh | change from the coarse |\n|---|---|---|\n"
          + "\n".join(lines) + "\n")
    _put(project, name, "report.md", md.encode())
    return (f"Solved {name} in {time.time() - t0:.1f} s: {c['cells']} → {fn['cells']} cells, P{spec['degree']} "
            f"({out}: {', '.join(files)}).\nquantity | fine mesh | change from the coarse (error estimate)\n"
            + "\n".join(f"{q} | {_fmt(v)} | {_fmt(d)}" for q, v, d in rows))


if __name__ == "__main__":
    server.run()
