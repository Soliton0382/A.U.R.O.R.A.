# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Slicer presets built from a vendor's sources (N180): the chain resolved, the nozzle checked. Invented vendor."""
import json

import pytest

from aurora import prt_profiles as P


def _tree(tmp_path, procs):
    v = tmp_path / "Vendor"
    (v / "machine").mkdir(parents=True)
    (v / "process").mkdir()
    (v / "filament").mkdir()
    w = lambda p, d: (v / p).write_text(json.dumps(d))
    w("machine/common.json", {"name": "m_common", "type": "machine", "instantiation": "false", "bed": "x"})
    for nz in ("0.4", "0.6"):
        w(f"machine/m{nz}.json", {"name": f"Toy One {nz} nozzle", "type": "machine", "instantiation": "true",
                                  "inherits": "m_common", "nozzle_diameter": [nz]})
    w("process/common.json", {"name": "p_common", "type": "process", "instantiation": "false", "line_width": "0.42",
                              "compatible_printers": ["Toy One 0.4 nozzle"], "layer_height": "0.2"})
    for name, extra in procs.items():
        w(f"process/{name}.json", {"name": name, "type": "process", "instantiation": "true", "inherits": "p_common",
                                   **extra})
    w("filament/f.json", {"name": "Toy PLA", "type": "filament", "instantiation": "true",
                          "compatible_printers": ["Toy One 0.4 nozzle", "Toy One 0.6 nozzle"]})
    return v


def test_the_chain_is_resolved_and_the_child_wins(tmp_path):
    v = _tree(tmp_path, {"std": {"layer_height": "0.16"}})
    full = P.resolve("std", P.index(v))
    assert full["layer_height"] == "0.16" and full["line_width"] == "0.42" and "inherits" not in full


def test_compatibility_comes_from_the_parent_too(tmp_path):
    v = _tree(tmp_path, {"std": {}})
    r = P.build(v, "Toy One", tmp_path / "out")
    assert r["nozzles"]["0.4"]["process"] == ["std"] and r["nozzles"]["0.6"]["process"] == []
    assert r["nozzles"]["0.6"]["filament"] == ["Toy PLA"]
    m = json.loads((tmp_path / "out" / "0.4" / "machine.json").read_text())
    assert m["bed"] == "x" and m["nozzle_diameter"] == ["0.4"]


def test_a_process_gets_the_printer_s_own_plate(tmp_path):
    v = _tree(tmp_path, {"std": {}})
    mf = v / "machine" / "m0.4.json"
    mf.write_text(json.dumps({**json.loads(mf.read_text()), "default_bed_type": "Textured PEI Plate"}))
    P.build(v, "Toy One", tmp_path / "out")
    proc = json.loads((tmp_path / "out" / "0.4" / "process" / "std.json").read_text())
    assert proc["curr_bed_type"] == "Textured PEI Plate"


def test_a_process_of_another_nozzle_is_never_written(tmp_path):
    # the wizard's mistake of 4 Dec: the 0.6 mm nozzle's 0.62 lines filed under the 0.4 mm machine
    v = _tree(tmp_path, {"good": {}, "wrong": {"line_width": "0.62", "outer_wall_line_width": "0.62"}})
    r = P.build(v, "Toy One", tmp_path / "out")
    row = r["nozzles"]["0.4"]
    assert row["process"] == ["good"] and row["refused"][0]["name"] == "wrong"
    assert not (tmp_path / "out" / "0.4" / "process" / "wrong.json").exists()


def test_the_first_layer_may_be_wider_but_not_too_wide():
    assert P.check_process({"initial_layer_line_width": "0.6"}, 0.4) == []          # 1.5×, as the vendor's 0.2
    assert P.check_process({"initial_layer_line_width": "0.7"}, 0.4)               # 1.75×
    assert P.check_process({"layer_height": "0.36"}, 0.4)                          # 90 % of the nozzle
    assert P.check_process({"line_width": "105%"}, 0.4) == []                      # the slicer's own percentages


def test_a_loop_or_a_missing_parent_is_refused(tmp_path):
    idx = {"a": {"name": "a", "inherits": "b"}, "b": {"name": "b", "inherits": "a"}}
    with pytest.raises(P.ProfileError):
        P.resolve("a", idx)
    with pytest.raises(P.ProfileError):
        P.resolve("c", {"c": {"name": "c", "inherits": "nowhere"}})
