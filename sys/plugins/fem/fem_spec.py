# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""A finite-element problem as Aurora writes it, checked before FEniCSx sees it (plain Python: Aurora's side).

−∇·(k ∇u) = f on a rectangle, a disk, an annulus or a box; each side fixed (value), fed (flux) or insulated. The
source f is a number or a formula of x, y, z with only the words in WORDS — it is evaluated by FEniCSx's Python, so
nothing else may pass. The sizes are capped so that the run (two meshes) stays within a couple of minutes on the CPU
(measured: M355).
"""
from __future__ import annotations

import math
import re

SIDES = {"rectangle": ("left", "right", "bottom", "top"), "box": ("left", "right", "bottom", "top", "front", "back"),
         "disk": ("outer",), "annulus": ("outer", "inner")}
DIMS = {"rectangle": ("w", "h"), "box": ("w", "h", "d"), "disk": ("r",), "annulus": ("r", "r_in")}
WORDS = {"x", "y", "z", "pi", "sin", "cos", "exp", "sqrt", "log", "tanh", "abs"}
FORMULA = re.compile(r"[0-9xyz.+\-*/^() ,a-z]{1,300}")
NUMBER = re.compile(r"(?<![a-z_])\d+\.?\d*(?:e[+-]?\d+)?|\.\d+(?:e[+-]?\d+)?")
# the coarse mesh's divisions per side, at most (the fine one is twice as many): 2-D 64 (8 192 triangles, a light
# picture), 3-D 12 with P2 or 16 with P1 (the fine 3-D mesh: up to 196 608 tetrahedra)
MAX_N = {2: 64, 3: {1: 16, 2: 12, 3: 8}}
MAX_PROBES = 20
# C777: the cells, whatever the shape (n counted only one side: a 1 × 10⁶ rectangle gave 3·10¹⁰ fine triangles)
MAX_ASPECT, MAX_TEXT = 64, 200


class SpecError(ValueError):
    pass


def _num(v, what: str, positive: bool = False) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise SpecError(f"{what}: a number") from None
    if not math.isfinite(x) or abs(x) > 1e12 or positive and x <= 0:
        raise SpecError(f"{what}: a finite number{' above 0' if positive else ''}")
    return x


def formula(f) -> float | str:
    """C777 (28 Nov, the audit): read as a Python expression tree, not only by its characters — numbers, x y z pi,
    the functions in WORDS called by name, + - * / and powers with a small constant exponent (9^9^9 pinned a core for
    the whole timeout)."""
    import ast
    if isinstance(f, (int, float)) and not isinstance(f, bool):
        return _num(f, "f")
    text = str(f or "").strip().lower()
    if not FORMULA.fullmatch(text) or "__" in text:
        raise SpecError("f: a number or a formula of x, y, z with + - * / ^ ( ) and pi sin cos exp sqrt log tanh abs")
    words = set(re.findall(r"[a-z_]+", NUMBER.sub(" ", text)))
    if not words <= WORDS:
        raise SpecError(f"f: unknown words {', '.join(sorted(words - WORDS))} (allowed: {', '.join(sorted(WORDS))})")
    try:
        tree = ast.parse(text.replace("^", "**"), mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        raise SpecError("f: not a formula") from None
    funcs = WORDS - {"x", "y", "z", "pi"}
    ops = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.USub, ast.UAdd)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Expression, ast.Load) + ops):
            continue
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool) \
                and abs(node.value) <= 1e12:
            continue
        if isinstance(node, ast.Name) and node.id in WORDS:
            continue
        if isinstance(node, ast.BinOp):
            if isinstance(node.op, ast.Pow):
                e = node.right.operand if isinstance(node.right, ast.UnaryOp) else node.right
                if not (isinstance(e, ast.Constant) and isinstance(e.value, (int, float)) and abs(e.value) <= 10):
                    raise SpecError("f: a power's exponent is a number between -10 and 10")
            continue
        if isinstance(node, ast.UnaryOp):
            continue
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in funcs \
                and len(node.args) == 1 and not node.keywords:
            continue
        raise SpecError(f"f: {type(node).__name__} is not allowed in a formula")
    return text


ALIAS = {"type": "kind", "shape": "kind", "width": "w", "height": "h", "depth": "d", "radius": "r",
         "r_out": "r", "inner_radius": "r_in", "outer_radius": "r"}


def _geometry(g: dict) -> dict:
    """C773 (28 Nov, the agent's first run: 6 calls refused before the right one): the obvious other spellings taken —
    type/width/height/radius, a rectangle as xmin..xmax (from 0)."""
    g = {ALIAS.get(k, k): v for k, v in dict(g or {}).items()}
    for a, lo, hi in (("w", "xmin", "xmax"), ("h", "ymin", "ymax"), ("d", "zmin", "zmax")):
        if a not in g and hi in g:
            if float(g.get(lo, 0) or 0) != 0:
                raise SpecError(f"geometry: the corner is at 0,0 — give {a} (the size), not {lo}={g[lo]}")
            g[a] = g[hi]
    return g


def _boundary(b, kind: str) -> dict:
    """A side's number is its value; «all» (or «*») is every side; {"type": "dirichlet", "value": v} a value."""
    b = dict(b or {})
    if "value" in b and not set(b) & set(SIDES[kind]):     # one condition for named sides: {"value", "boundaries"}
        names = b.get("boundaries") or b.get("sides") or ["all"]
        cond = {"flux": b["value"]} if str(b.get("type", "")).lower() in ("neumann", "flux") else {"value": b["value"]}
        b = {n: cond for n in (names if isinstance(names, list) else [names])}
    out = {}
    for side, v in b.items():
        sides = SIDES[kind] if side in ("all", "*", "every") else (side,)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            v = {"value": v}
        elif isinstance(v, dict) and "value" in v and str(v.get("type", "")).lower() in ("neumann", "flux"):
            v = {"flux": v["value"]}
        for s_ in sides:
            out[s_] = v
    return out


def _probe(p):
    if isinstance(p, dict):
        return [p[c] for c in ("x", "y", "z") if c in p]
    return p


def check(geometry: dict, k, f, boundary: dict, degree: int = 2, n: int = 16, probes: list | None = None) -> dict:
    g = _geometry(geometry)
    kind = g.get("kind")
    if kind not in SIDES:
        raise SpecError(f"geometry.kind: one of {', '.join(SIDES)} — e.g. {{\"kind\": \"rectangle\", \"w\": 1, \"h\": 1}}")
    out_g = {"kind": kind} | {d: _num(g.get(d), f"geometry.{d}", positive=True) for d in DIMS[kind]}
    if kind == "annulus" and out_g["r_in"] >= out_g["r"]:
        raise SpecError("geometry: r_in below r")
    dim = 3 if kind == "box" else 2
    if not isinstance(boundary, dict) or not boundary:
        raise SpecError(f"boundary: each side ({', '.join(SIDES[kind])}) with value, flux or insulated — e.g. "
                        '{"left": {"value": 0}, "right": {"flux": 5}} or {"all": 0}')
    boundary = _boundary(boundary, kind)
    bc = {}
    for side, b in boundary.items():
        if side not in SIDES[kind]:
            raise SpecError(f"boundary: {side} is not a side of a {kind} ({', '.join(SIDES[kind])})")
        b = dict(b or {})
        if "value" in b:
            bc[side] = {"value": _num(b["value"], f"boundary.{side}.value")}
        elif "flux" in b:
            bc[side] = {"flux": _num(b["flux"], f"boundary.{side}.flux")}
        elif b.get("insulated") or not b:
            continue                                     # no term: k ∇u·n = 0
        else:
            raise SpecError(f"boundary.{side}: value, flux or insulated")
    if not any("value" in b for b in bc.values()):
        raise SpecError("boundary: at least one side with a value (otherwise u is fixed only up to a constant)")
    degree = int(degree)
    if degree not in (1, 2, 3):
        raise SpecError("degree: 1, 2 or 3")
    cap = MAX_N[2] if dim == 2 else MAX_N[3][degree]
    n = int(n)
    if not 2 <= n <= cap:
        raise SpecError(f"n: 2 to {cap} divisions per side for this problem (the fine mesh has twice as many)")
    dims = [out_g[d] for d in DIMS[kind]] if kind in ("rectangle", "box") else [1.0]
    if max(dims) / min(dims) > MAX_ASPECT:
        raise SpecError(f"geometry: the longest side at most {MAX_ASPECT} times the shortest (a finer n instead)")
    if kind in ("rectangle", "box"):                  # the divisions of every side, as fem_solve makes them
        cells = 1
        for d_ in dims:
            cells *= max(1, round(n * d_ / out_g["w"]))
        if cells > cap ** dim:
            most = max(2, int(cap * out_g["w"] / max(dims)))
            raise SpecError(f"n: {n} along w makes {cells} cells for this shape (at most {cap ** dim}): n ≤ {most}")
    if probes is not None and (not isinstance(probes, list) or len(probes) > MAX_PROBES):
        raise SpecError(f"probes: a list of at most {MAX_PROBES} points")
    pts = []
    for p in map(_probe, probes or []):
        if not isinstance(p, (list, tuple)) or len(p) != dim:
            raise SpecError(f"probes: points of {dim} coordinates")
        pts.append([_num(c, "probe") for c in p])
    return {"geometry": out_g, "k": _num(k, "k", positive=True), "f": formula(f), "boundary": bc, "degree": degree,
            "n": n, "probes": pts}


def report(results: dict) -> list[tuple[str, float, float | None]]:
    """(quantity, fine value, the change from the coarse mesh): the change is the run's own error estimate."""
    c, fn = results["coarse"], results["fine"]
    rows = [(q, fn[q], abs(fn[q] - c[q])) for q in ("min", "max", "mean", "max_grad")]
    rows += [(f"flux_out.{s}", v, abs(v - c["flux_out"][s])) for s, v in fn["flux_out"].items()]
    for i, v in enumerate(fn.get("probes") or []):
        old = (c.get("probes") or [None] * (i + 1))[i]
        rows.append((f"probe[{i}]", v, None if v is None or old is None else abs(v - old)))
    return rows
