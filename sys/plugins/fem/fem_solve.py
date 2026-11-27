# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Run by FEniCSx's own Python (sys/runtime/fenicsx), never by Aurora's: `python -I fem_solve.py <folder>`.

Reads <folder>/problem.json (checked by fem_spec in the plugin), solves −∇·(k ∇u) = f with Lagrange elements on the
mesh asked and again on one twice as fine, and writes into <folder>: results.json (both meshes' numbers), field.json
(the fine mesh's triangles and values, 2-D only, for the picture) and solution.pvd/.vtu (for ParaView).
"""
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import ufl
from dolfinx import fem, geometry, io, mesh
from dolfinx.fem.petsc import LinearProblem
from mpi4py import MPI

COMM = MPI.COMM_WORLD
SAFE = {"pi": math.pi, "sin": ufl.sin, "cos": ufl.cos, "exp": ufl.exp, "sqrt": ufl.sqrt, "log": ufl.ln,
        "tanh": ufl.tanh, "abs": abs}


def _mesh(g: dict, n: int):
    kind = g["kind"]
    if kind == "rectangle":
        return mesh.create_rectangle(COMM, [[0.0, 0.0], [g["w"], g["h"]]], [n, max(1, round(n * g["h"] / g["w"]))],
                                     mesh.CellType.triangle)
    if kind == "box":
        m = [n, max(1, round(n * g["h"] / g["w"])), max(1, round(n * g["d"] / g["w"]))]
        return mesh.create_box(COMM, [[0.0, 0.0, 0.0], [g["w"], g["h"], g["d"]]], m, mesh.CellType.tetrahedron)
    import gmsh
    from dolfinx.io import gmshio
    gmsh.initialize(readConfigFiles=False)            # C777: never a planted .gmshrc («System "…"» runs a shell)
    gmsh.option.setNumber("General.Terminal", 0)
    gmsh.model.add("m")
    outer = gmsh.model.occ.addDisk(0, 0, 0, g["r"], g["r"])
    if kind == "annulus":
        inner = gmsh.model.occ.addDisk(0, 0, 0, g["r_in"], g["r_in"])
        gmsh.model.occ.cut([(2, outer)], [(2, inner)])
    gmsh.model.occ.synchronize()
    gmsh.model.addPhysicalGroup(2, [s[1] for s in gmsh.model.getEntities(2)], 1)
    size = 2 * math.pi * g["r"] / (4 * n)
    gmsh.option.setNumber("Mesh.CharacteristicLengthMin", size)
    gmsh.option.setNumber("Mesh.CharacteristicLengthMax", size)
    gmsh.model.mesh.generate(2)
    out = gmshio.model_to_mesh(gmsh.model, COMM, 0, gdim=2)
    gmsh.finalize()
    return out[0]


def _sides(g: dict) -> dict:
    """Each named side as a test on the boundary's points."""
    kind, tol = g["kind"], 1e-9 * max(g.get("w", 0), g.get("h", 0), g.get("d", 0), g.get("r", 0), 1.0)
    if kind in ("rectangle", "box"):
        out = {"left": lambda x: np.isclose(x[0], 0.0, atol=tol), "right": lambda x: np.isclose(x[0], g["w"], atol=tol),
               "bottom": lambda x: np.isclose(x[1], 0.0, atol=tol), "top": lambda x: np.isclose(x[1], g["h"], atol=tol)}
        if kind == "box":
            out |= {"front": lambda x: np.isclose(x[2], 0.0, atol=tol), "back": lambda x: np.isclose(x[2], g["d"], atol=tol)}
        return out
    rr = lambda x: np.sqrt(x[0] ** 2 + x[1] ** 2)       # noqa: E731
    h = 0.02 * g["r"]                                    # the polygon's points lie a little inside the circle
    out = {"outer": lambda x: rr(x) > g["r"] - h}
    if kind == "annulus":
        out["inner"] = lambda x: rr(x) < g["r_in"] + 0.02 * g["r_in"]
    return out


def _expr(text, x):
    if isinstance(text, (int, float)):
        return float(text)
    ns = dict(SAFE, x=x[0], y=x[1], z=x[2] if len(x) > 2 else 0.0)
    return eval(str(text).replace("^", "**"), {"__builtins__": {}}, ns)   # noqa: S307 — fem_spec allowed only SAFE words


def solve(spec: dict, n: int) -> tuple[dict, object]:
    t0 = time.time()
    g = spec["geometry"]
    msh = _mesh(g, n)
    tdim = msh.topology.dim
    msh.topology.create_connectivity(tdim - 1, tdim)
    V = fem.functionspace(msh, ("Lagrange", int(spec["degree"])))
    x = ufl.SpatialCoordinate(msh)
    k = fem.Constant(msh, float(spec["k"]))
    f = _expr(spec["f"], x)
    sides = _sides(g)
    facets, marks = [], []
    seen: set[int] = set()
    for i, (name, test) in enumerate(sides.items(), 1):
        fs = np.array([f for f in mesh.locate_entities_boundary(msh, tdim - 1, test) if f not in seen], dtype=np.int32)
        seen.update(fs.tolist())                          # a facet on two sides (none here) goes to the first
        facets.append(fs)
        marks.append(np.full(len(fs), i, dtype=np.int32))
    order = np.argsort(np.concatenate(facets)) if facets else []
    tags = mesh.meshtags(msh, tdim - 1, np.concatenate(facets)[order].astype(np.int32), np.concatenate(marks)[order])
    ds = ufl.Measure("ds", domain=msh, subdomain_data=tags)
    ids = {name: i for i, name in enumerate(sides, 1)}
    u, v = ufl.TrialFunction(V), ufl.TestFunction(V)
    a = k * ufl.dot(ufl.grad(u), ufl.grad(v)) * ufl.dx
    L = f * v * ufl.dx if not isinstance(f, float) or f else fem.Constant(msh, 0.0) * v * ufl.dx
    bcs = []
    for name, bc in spec["boundary"].items():
        if "value" in bc:
            dofs = fem.locate_dofs_topological(V, tdim - 1, tags.find(ids[name]))
            bcs.append(fem.dirichletbc(fem.Constant(msh, float(bc["value"])), dofs, V))
        elif "flux" in bc:                                # k ∇u·n = q: what enters through that side
            L = L + fem.Constant(msh, float(bc["flux"])) * v * ds(ids[name])
    uh = LinearProblem(a, L, bcs=bcs, petsc_options={"ksp_type": "preonly", "pc_type": "lu"}).solve()
    n_out = ufl.FacetNormal(msh)
    area = fem.assemble_scalar(fem.form(fem.Constant(msh, 1.0) * ufl.dx))
    res = {"n": n, "cells": msh.topology.index_map(tdim).size_local, "dofs": V.dofmap.index_map.size_global,
           "min": float(uh.x.array.min()), "max": float(uh.x.array.max()),
           "mean": float(fem.assemble_scalar(fem.form(uh * ufl.dx)) / area),
           "flux_out": {s: float(fem.assemble_scalar(fem.form(-k * ufl.dot(ufl.grad(uh), n_out) * ds(i))))
                        for s, i in ids.items()}}
    W = fem.functionspace(msh, ("DG", 0, (tdim,)))
    grad = fem.Function(W)
    grad.interpolate(fem.Expression(ufl.grad(uh), W.element.interpolation_points()))
    res["max_grad"] = float(np.linalg.norm(grad.x.array.reshape(-1, tdim), axis=1).max())
    pts = [list(p) + [0.0] * (3 - len(p)) for p in spec.get("probes", [])]
    if pts:
        P = np.array(pts, dtype=float)
        tree = geometry.bb_tree(msh, tdim)
        cells = geometry.compute_colliding_cells(msh, geometry.compute_collisions_points(tree, P), P)
        res["probes"] = [float(uh.eval(P[i], cells.links(i)[:1])[0]) if len(cells.links(i)) else None
                         for i in range(len(P))]
    res["seconds"] = round(time.time() - t0, 2)
    return res, uh


def main(folder: Path) -> None:
    spec = json.loads((folder / "problem.json").read_text(encoding="utf-8"))
    coarse, uc = solve(spec, int(spec["n"]))
    fine, uh = solve(spec, 2 * int(spec["n"]))
    with io.VTKFile(COMM, str(folder / "solution.pvd"), "w") as vtk:
        vtk.write_function(uh)
    if uc.function_space.mesh.topology.dim == 2:          # the picture from the coarse mesh: a light SVG
        P1 = fem.functionspace(uc.function_space.mesh, ("Lagrange", 1))
        u1 = fem.Function(P1)
        u1.interpolate(uc)
        xy = P1.tabulate_dof_coordinates()[:, :2]
        tri = P1.dofmap.list
        (folder / "field.json").write_text(json.dumps({"xy": np.round(xy, 9).tolist(), "tri": tri.tolist(),
                                                       "u": u1.x.array.tolist()}), encoding="utf-8")
    (folder / "results.json").write_text(json.dumps({"coarse": coarse, "fine": fine}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
