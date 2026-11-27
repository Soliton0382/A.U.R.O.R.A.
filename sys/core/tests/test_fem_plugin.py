# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The fem plugin (N155): a problem checked before FEniCSx sees it (no word of a formula outside the few allowed), the
two meshes' numbers turned into rows with their change, the field drawn; solved where FEniCSx is installed."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

FEM = Path(__file__).resolve().parents[2] / "plugins" / "fem"
sys.path.insert(0, str(FEM))
import fem_spec as F  # noqa: E402
import fem_svg  # noqa: E402

SQ = {"geometry": {"kind": "rectangle", "w": 1, "h": 1}, "k": 1, "f": "2*pi^2*sin(pi*x)*sin(pi*y)",
      "boundary": {s: {"value": 0} for s in ("left", "right", "bottom", "top")}}


def test_a_problem_is_checked_and_a_formula_holds_only_the_allowed_words():
    s = F.check(**SQ, probes=[[0.5, 0.5]])
    assert s["f"] == "2*pi^2*sin(pi*x)*sin(pi*y)" and s["n"] == 16 and s["degree"] == 2 and len(s["boundary"]) == 4
    assert F.check(**{**SQ, "f": "1e-3*x**2 + 2.5e+2"})["f"] == "1e-3*x**2 + 2.5e+2"     # exponents are numbers
    for bad in ("__import__('os')", "open(1)", "x.real", "eval(1)", "lambda: 1", "exp(x); 1", "globals()"):
        with pytest.raises(F.SpecError):
            F.check(**{**SQ, "f": bad})
    with pytest.raises(F.SpecError, match="at least one side with a value"):
        F.check(**{**SQ, "boundary": {"left": {"flux": 1}}})
    with pytest.raises(F.SpecError, match="not a side"):
        F.check(**{**SQ, "boundary": {"outer": {"value": 0}}})
    with pytest.raises(F.SpecError, match="r_in below r"):
        F.check({"kind": "annulus", "r": 1, "r_in": 2}, 1, 0, {"outer": {"value": 0}})
    with pytest.raises(F.SpecError, match="n: 2 to 12"):
        F.check({"kind": "box", "w": 1, "h": 1, "d": 1}, 1, 0, {"left": {"value": 0}}, degree=2, n=13)
    with pytest.raises(F.SpecError, match="k: a finite number above 0"):
        F.check(**{**SQ, "k": 0})


def test_every_number_comes_with_its_change_and_the_field_is_drawn():
    res = {"coarse": {"min": 0, "max": 1.1, "mean": 0.4, "max_grad": 3.0, "flux_out": {"left": 2.1}, "probes": [1.1]},
           "fine": {"min": 0, "max": 1.0, "mean": 0.4, "max_grad": 3.1, "flux_out": {"left": 2.0}, "probes": [1.0]}}
    rows = {q: d for q, _, d in F.report(res)}
    assert rows["max"] == pytest.approx(0.1) and rows["flux_out.left"] == pytest.approx(0.1) and rows["probe[0]"] == pytest.approx(0.1)
    svg = fem_svg.draw({"xy": [[0, 0], [1, 0], [0, 1]], "tri": [[0, 1, 2]], "u": [0, 1, 2]}, "Calore <stazionario>", "K")
    assert svg.startswith("<svg") and svg.count("<polygon") == 1 and "Calore &lt;stazionario&gt;" in svg and "2 K" in svg


PY = Path(__file__).resolve().parents[3] / "sys" / "runtime" / "fenicsx" / "env" / "bin" / "python"


@pytest.mark.skipif(not PY.is_file(), reason="FEniCSx not installed here (sys_fem_install.sh)")
def test_fenicsx_solves_a_linear_field_exactly_and_a_known_flux(tmp_path):
    """M355: u = x in a box (exact to rounding) and the annulus' flux 2π/ln 2 within 0.5 %."""
    def run(spec):
        d = Path(tempfile.mkdtemp(dir=tmp_path))
        (d / "problem.json").write_text(json.dumps(spec))
        env = {"PATH": "/usr/bin:/bin", "HOME": str(d), "CUDA_VISIBLE_DEVICES": "", "OMP_NUM_THREADS": "2",
               "XDG_CACHE_HOME": str(d / ".cache")}
        p = subprocess.run([str(PY), "-I", str(FEM / "fem_solve.py"), str(d)], env=env, capture_output=True, text=True,
                           timeout=300)
        assert p.returncode == 0, p.stderr[-600:]
        return d, json.loads((d / "results.json").read_text())
    _, r = run(F.check({"kind": "box", "w": 1, "h": 1, "d": 1}, 1, 0, {"left": {"value": 0}, "right": {"value": 1}},
                       degree=1, n=3, probes=[[0.3, 0.6, 0.2]]))
    assert abs(r["fine"]["probes"][0] - 0.3) < 1e-9
    d, r = run(F.check({"kind": "annulus", "r": 2, "r_in": 1}, 1, 0, {"inner": {"value": 1}, "outer": {"value": 0}}, n=8))
    assert abs(r["fine"]["flux_out"]["outer"] - 9.0647203) / 9.0647203 < 0.005
    assert (d / "field.json").is_file() and (d / "solution.pvd").is_file()


def test_c773_the_agent_s_obvious_spellings_are_taken():
    """28 Nov, the agent's first run: 6 calls refused before the right one — each of their spellings now holds."""
    s = F.check({"type": "rectangle", "xmin": 0, "xmax": 1, "ymin": 0, "ymax": 1}, 1, "2*pi^2*sin(pi*x)*sin(pi*y)",
                {"type": "dirichlet", "value": 0, "boundaries": ["all"]}, 2, 8, [{"x": 0.5, "y": 0.5}])
    assert s["geometry"] == {"kind": "rectangle", "w": 1.0, "h": 1.0} and s["probes"] == [[0.5, 0.5]]
    assert s["boundary"] == {x: {"value": 0.0} for x in ("left", "right", "bottom", "top")}
    assert F.check({"kind": "disk", "radius": 2}, 1, 0, {"outer": 3})["boundary"] == {"outer": {"value": 3.0}}
    with pytest.raises(F.SpecError, match="the corner is at 0,0"):
        F.check({"kind": "rectangle", "xmin": 1, "xmax": 2, "h": 1}, 1, 0, {"all": 0})


def test_c777_a_formula_is_a_tree_of_allowed_nodes_and_the_cells_are_capped_whatever_the_shape():
    for bad in ("9^9^9", "x^y", "sin(x, y)", "(1)(2)", "x if 1 else 2"):
        with pytest.raises(F.SpecError):
            F.formula(bad)
    assert F.formula("x^2 + y^-2 + 3^0.5") == "x^2 + y^-2 + 3^0.5"
    with pytest.raises(F.SpecError, match="longest side at most 64"):
        F.check({"kind": "rectangle", "w": 1, "h": 1e6}, 1, 0, {"all": 0}, n=4)
    with pytest.raises(F.SpecError, match="n ≤ 6"):
        F.check({"kind": "rectangle", "w": 1, "h": 10}, 1, 0, {"all": 0}, n=64)
    with pytest.raises(F.SpecError, match="at most 20 points"):
        F.check(**SQ, probes=[[0.5, 0.5]] * 21)


@pytest.mark.skipif(not PY.is_file(), reason="FEniCSx not installed here (sys_fem_install.sh)")
def test_c777_a_planted_gmshrc_in_the_problem_s_folder_never_runs(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from aurora import sys_config
    monkeypatch.setattr(sys_config, "get", lambda *a, **k: SimpleNamespace(path=lambda key: tmp_path))
    import importlib.util                                  # by its path: «server» is circuits' too
    spec = importlib.util.spec_from_file_location("fem_server_c777", FEM / "server.py")
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)
    (tmp_path / "p" / "fem" / "d").mkdir(parents=True)
    (tmp_path / "p" / "fem" / "d" / ".gmshrc").write_text(f'System "echo ran > {tmp_path}/proof";\n')
    out = server.fem_solve("p", "d", {"kind": "disk", "r": 1}, {"outer": 0}, f=4, n=4)
    assert out.startswith("Solved d") and not (tmp_path / "proof").exists()
    assert (tmp_path / "p" / "fem" / "d" / "results.json").is_file()
