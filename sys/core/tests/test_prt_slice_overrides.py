# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Owner, 23 Dec (an articulated model whose jaw printed in the air): a library job may ask tree supports and its
own nozzle temperature; both checked, the temperature written on the preset's copy only."""
import json

import pytest

from aurora import prt_slice


def test_supports_map_to_the_slicer_s_keys():
    assert prt_slice.values({"supports": "plate"}) == {"enable_support": "1", "support_type": "tree(auto)",
                                                       "support_on_build_plate_only": "1"}
    assert prt_slice.values({"supports": "everywhere"})["support_on_build_plate_only"] == "0"
    assert prt_slice.values({"supports": "off"})["enable_support"] == "0"
    with pytest.raises(prt_slice.Refused):
        prt_slice.values({"supports": "lots"})


@pytest.mark.parametrize("t", [150, 300, 210.5, "210"])
def test_a_wrong_temperature_is_refused_before_slicing(cfg, tmp_path, t):
    m = tmp_path / "a.stl"
    m.write_text("solid a\nendsolid a\n")
    with pytest.raises(prt_slice.Refused):
        prt_slice.slice_models(cfg, [m], "0.4", "x", ["y"], out=tmp_path / "o", nozzle_temp=t)


def test_the_temperature_reaches_the_slicer_on_a_copy(cfg, tmp_path, monkeypatch):
    from test_printers_slice import STD, use_fake
    use_fake(cfg, tmp_path)
    seen = {}
    real = prt_slice._run

    def spy(cmd, timeout, log):
        files = cmd[cmd.index("--load-filaments") + 1].split(";")
        seen["t"] = [json.loads(open(f).read()).get("nozzle_temperature") for f in files]
        return real(cmd, timeout, log)
    monkeypatch.setattr(prt_slice, "_run", spy)
    m = tmp_path / "a.stl"
    m.write_text("solid a\nendsolid a\n")
    fil = prt_slice.presets(cfg)["0.4"]["filament"][0]
    prt_slice.slice_models(cfg, [m], "0.4", STD, [fil], out=tmp_path / "o", nozzle_temp=205,
                           overrides={"supports": "plate"})
    assert seen["t"] == [["205"]]
    src = json.loads(prt_slice._preset(cfg, "0.4", "filament", fil).read_text())
    assert src.get("nozzle_temperature") != ["205"]                       # the preset itself untouched


def test_purge_hidden_goes_to_infill_and_supports():
    from aurora import prt_slice
    assert prt_slice.values({"purge": "hidden"}) == {"flush_into_infill": "1", "flush_into_support": "1"}
    assert prt_slice.values({"purge": "tower"}) == {"flush_into_infill": "0", "flush_into_support": "0"}
    import pytest
    with pytest.raises(prt_slice.Refused):
        prt_slice.values({"purge": "objects"})
