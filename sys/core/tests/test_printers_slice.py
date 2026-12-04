# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N180 phase B, the slicer's wrapper (prt_slice) against a stand-in command (fake_slicer.py: no slicer installed in
the tests): the job's folder and the presets' put into the command, a process for another nozzle refused before any
run, the slicer's own reason said, a timeout stopped and its folder removed, per-part settings and a colour change
written into the slicer's 3MF, and the slicer missing for this account said plainly."""
import json
import sys
import time
import zipfile
from pathlib import Path

import pytest

from aurora import prt_slice

HERE = Path(__file__).resolve().parent
STD, WIDE = "Std 0.4", "Wide lines"


def presets_tree(root: Path) -> Path:
    """A presets folder in prt_profiles' shape: one fitting process, one listed that does not fit (0.62 mm lines on a
    0.4 mm nozzle, the wizard's mistake of C861), two filaments."""
    d = root / "presets"
    for k in ("process", "filament"):
        (d / "0.4" / k).mkdir(parents=True)
    (d / "0.4" / "machine.json").write_text(json.dumps({"name": "Test printer 0.4 nozzle", "nozzle_diameter": ["0.4"]}))
    (d / "0.4" / "process" / f"{STD}.json").write_text(json.dumps({"name": STD, "layer_height": "0.2",
                                                                    "line_width": "0.42", "sparse_infill_density": "15%"}))
    (d / "0.4" / "process" / f"{WIDE}.json").write_text(json.dumps({"name": WIDE, "layer_height": "0.2",
                                                                     "line_width": "0.62"}))
    for f in ("Test PLA", "Test PLA Galaxy", "Test PETG"):
        (d / "0.4" / "filament" / f"{f}.json").write_text(json.dumps({"name": f}))
    (d / "index.json").write_text(json.dumps({"nozzles": {"0.4": {"machine": "Test printer 0.4 nozzle",
                                                                   "process": [STD, WIDE],
                                                                   "filament": ["Test PLA", "Test PLA Galaxy", "Test PETG"]}}}))
    return d


def use_fake(cfg, root: Path, mode: str = "ok") -> Path:
    rec = root / "calls.jsonl"
    cfg.values["AURORA_SLICER_CMD"] = f"{sys.executable} {HERE / 'fake_slicer.py'} --record {rec} --mode {mode}"
    cfg.values["AURORA_SLICER_PROFILES"] = str(presets_tree(root) if not (root / "presets").exists() else root / "presets")
    prt_slice._checked.clear()
    return rec


def calls(rec: Path) -> list[dict]:
    return [json.loads(x) for x in rec.read_text().splitlines()] if rec.exists() else []


def stl(path: Path) -> Path:
    path.write_text("solid x\nendsolid x\n")
    return path


def test_one_model_one_run_and_the_statistics(cfg, tmp_path):
    rec = use_fake(cfg, tmp_path)
    r = prt_slice.slice_models(cfg, [stl(tmp_path / "cube.stl")], "0.4", STD, ["Test PLA"], out=tmp_path / "out")
    st = r["plates"][0]["stats"]
    assert st["weight_g"] == 2.75 and st["layers"] == 100 and st["filaments"][0]["id"] == 1
    assert r["plates"][0]["gcode"] == tmp_path / "out" / "plate_1.gcode" and r["warnings"] == []
    assert (tmp_path / "out" / "plate_1.statistics.json").is_file()
    (one,) = calls(rec)
    argv = one["argv"]
    data = Path(argv[argv.index("--datadir") + 1])
    assert data.name == "data" and not data.parent.exists()            # the job's folder removed after
    assert "--slice" in argv and "--export-3mf" not in argv and argv[-1].endswith("part_0.stl")


def test_overrides_reach_the_process_and_bad_values_are_refused(cfg, tmp_path):
    use_fake(cfg, tmp_path)
    r = prt_slice.slice_models(cfg, [stl(tmp_path / "c.stl")], "0.4", STD, ["Test PLA"], out=tmp_path / "o",
                               overrides={"density": 60, "pattern": "gyroid", "walls": 4})
    assert r["plates"][0]["stats"]["weight_g"] == 5.0                  # 2 + 0.05 × 60
    for bad in ({"density": 140}, {"pattern": "spaghetti"}, {"walls": 0}, {"colour": 1}):
        with pytest.raises(prt_slice.Refused):
            prt_slice.values(bad)


def test_a_process_that_does_not_fit_the_nozzle_never_runs(cfg, tmp_path):
    rec = use_fake(cfg, tmp_path)
    for process, nozzle, fil in ((WIDE, "0.4", ["Test PLA"]), ("../../x", "0.4", ["Test PLA"]),
                                 (STD, "0.6", ["Test PLA"]), (STD, "0.4", ["../Test PLA"])):
        with pytest.raises(prt_slice.Refused):
            prt_slice.slice_models(cfg, [stl(tmp_path / "c.stl")], nozzle, process, fil, out=tmp_path / "o")
    assert calls(rec) == []


def test_the_slicers_own_reason_and_the_timeout(cfg, tmp_path):
    use_fake(cfg, tmp_path, "fail")
    with pytest.raises(prt_slice.SliceError, match="temperature difference"):
        prt_slice.slice_models(cfg, [stl(tmp_path / "c.stl")], "0.4", STD, ["Test PLA"], out=tmp_path / "o")
    rec = use_fake(cfg, tmp_path, "sleep")
    t0 = time.monotonic()
    with pytest.raises(prt_slice.SliceError, match="more than 1 s"):
        prt_slice.slice_models(cfg, [stl(tmp_path / "c.stl")], "0.4", STD, ["Test PLA"], out=tmp_path / "o2",
                               timeout=1)
    took = time.monotonic() - t0
    argv = calls(rec)[-1]["argv"]
    assert took < 3.0 and not Path(argv[argv.index("--datadir") + 1]).parent.exists()
    print(json.dumps({"timeout_stopped_s": round(took, 2)}))


def test_parts_on_two_filaments_with_their_own_infill(cfg, tmp_path):
    rec = use_fake(cfg, tmp_path)
    models = [stl(tmp_path / "a.stl"), stl(tmp_path / "b.stl")]
    r = prt_slice.slice_models(cfg, models, "0.4", STD, ["Test PLA", "Test PLA Galaxy"], out=tmp_path / "o",
                               ids=[1, 2], objects=[None, {"density": 80, "walls": 4}])
    first, second, edited = calls(rec)                                  # the second run records its 3MF after its call
    assert "--export-3mf" in first["argv"] and first["argv"][first["argv"].index("--load-filament-ids") + 1] == "1,2"
    ms = edited["model_settings"]
    b = ms[ms.index('value="part_1.stl"'):]
    assert 'key="sparse_infill_density" value="80%"' in b and 'key="wall_loops" value="4"' in b
    assert "sparse_infill_density" not in ms[:ms.index('value="part_1.stl"')]
    st = r["plates"][0]["stats"]
    assert [f["id"] for f in st["filaments"]] == [1, 2] and [o["weight_g"] for o in st["objects"]] == [2.75, 6.0]
    assert "--slice" in second["argv"] and second["argv"][-1].endswith("plate.3mf")


def test_a_colour_change_at_a_height_only_on_one_filament(cfg, tmp_path):
    rec = use_fake(cfg, tmp_path)
    with pytest.raises(prt_slice.Refused, match="one filament"):
        prt_slice.slice_models(cfg, [stl(tmp_path / "a.stl"), stl(tmp_path / "b.stl")], "0.4", STD,
                               ["Test PLA", "Test PLA Galaxy"], out=tmp_path / "o", ids=[1, 2],
                               change={"z": 10, "filament": 2})
    r = prt_slice.slice_models(cfg, [stl(tmp_path / "a.stl")], "0.4", STD, ["Test PLA", "Test PLA Galaxy"],
                               out=tmp_path / "o2", ids=[1], change={"z": 10, "filament": 2})
    assert calls(rec)[-1]["change"] == {"z": 10.0, "filament": 2}
    assert [f["id"] for f in r["plates"][0]["stats"]["filaments"]] == [1, 2]


def test_the_command_gets_the_folders_and_a_missing_slicer_is_said(cfg, tmp_path):
    use_fake(cfg, tmp_path)
    cfg.values["AURORA_SLICER_CMD"] = "runner --filesystem={work} --filesystem={profiles}:ro --command=s app"
    words = prt_slice.argv(cfg, tmp_path / "job")
    assert words[1] == f"--filesystem={tmp_path / 'job'}" and words[2] == f"--filesystem={tmp_path / 'presets'}:ro"
    cfg.values["AURORA_SLICER_CMD"] = str(tmp_path / "no-such-slicer")
    prt_slice._checked.clear()
    a = prt_slice.available(cfg)
    assert a["ok"] is False and "not on this computer" in a["why"] and a["account"]
    use_fake(cfg, tmp_path, "nohelp")
    a = prt_slice.available(cfg)
    assert a["ok"] is False and "not installed for the account" in a["why"] and "not installed" in a["why"]
    use_fake(cfg, tmp_path)
    assert prt_slice.available(cfg)["ok"] is True


def test_the_slicer_never_writes_where_aurora_runs(cfg, tmp_path, monkeypatch):
    """C866: the slicer writes result.json in its working folder, even for --help — it was left in sys/core and at the
    repository's root. Every run happens in the job's own folder."""
    use_fake(cfg, tmp_path)
    here = tmp_path / "aurora-cwd"
    here.mkdir()
    monkeypatch.chdir(here)
    assert prt_slice.available(cfg)["ok"]
    prt_slice.slice_models(cfg, [stl(tmp_path / "c.stl")], "0.4", STD, ["Test PLA"], out=tmp_path / "o")
    prt_slice.slice_models(cfg, [stl(tmp_path / "a.stl"), stl(tmp_path / "b.stl")], "0.4", STD, ["Test PLA"],
                           out=tmp_path / "o2")
    assert list(here.iterdir()) == []


def test_the_slicers_3mf_keeps_every_other_file(tmp_path):
    src, dst = tmp_path / "s.3mf", tmp_path / "d.3mf"
    with zipfile.ZipFile(src, "w") as z:
        z.writestr("3D/3dmodel.model", "<model/>")
        z.writestr("Metadata/model_settings.config", '<config><object id="2"><metadata key="name" value="part_0.stl"/>'
                                                     '<metadata key="extruder" value="1"/><part id="1"/></object></config>')
    prt_slice._edit(src, dst, [{"wall_loops": "3"}], ["part_0.stl"], None)
    z = zipfile.ZipFile(dst)
    assert z.read("3D/3dmodel.model") == b"<model/>"
    ms = z.read("Metadata/model_settings.config").decode()
    assert ms.index('key="wall_loops"') < ms.index("<part")
    with pytest.raises(prt_slice.SliceError):
        prt_slice._edit(src, tmp_path / "e.3mf", [{"wall_loops": "3"}], ["part_9.stl"], None)


def test_a_real_slice_when_the_slicer_runs_here(cfg, tmp_path):
    """ONE real slice (M418) of an invented 20 mm cube, when the slicer and Aurora's presets are on this computer for
    this account (the owner's own shell today; never the mirror, a cage or CI): the wrapper's numbers are the
    statistics file's and the G-code's own."""
    import re
    from aurora import sys_config
    from test_prj_print import _box
    spec = {s["key"]: s for s in sys_config.load_schema()["settings"]}
    cfg.values["AURORA_SLICER_CMD"] = spec["AURORA_SLICER_CMD"]["recommended"]
    cfg.values["AURORA_SLICER_PROFILES"] = str(sys_config.CODE_ROOT / spec["AURORA_SLICER_PROFILES"]["recommended"])
    nozzle, process, fil = "0.4", "0.20mm Standard @Elegoo CC2 0.4 nozzle", "Elegoo PLA @ECC2"
    have = prt_slice.presets(cfg).get(nozzle) or {}
    if process not in have.get("process", []) or fil not in have.get("filament", []):
        pytest.skip("Aurora's slicer presets are not on this computer")
    prt_slice._checked.clear()
    if not prt_slice.available(cfg)["ok"]:
        pytest.skip("the slicer does not run for this account")
    (tmp_path / "cube.stl").write_text(_box("cube", 20, 20, 20))
    r = prt_slice.slice_models(cfg, [tmp_path / "cube.stl"], nozzle, process, [fil], out=tmp_path / "out")
    st = r["plates"][0]["stats"]
    raw = json.loads((tmp_path / "out" / "plate_1.statistics.json").read_text())["summary"]
    head = r["plates"][0]["gcode"].read_text(errors="replace")
    grams = float(re.search(r"^; total filament used \[g\] = ([\d.]+)", head, re.M).group(1))
    assert abs(st["time_s"] - raw["time"]) <= 1 and abs(st["weight_g"] - raw["weight"]) <= 0.01
    assert abs(st["weight_g"] - grams) <= 0.01 and st["layers"] == 100
    assert 3 <= st["weight_g"] <= 9 and 8 * 60 <= st["time_s"] <= 45 * 60
    print(json.dumps({"real_slice_s": r["seconds"], "time_s": st["time_s"], "weight_g": st["weight_g"]}))


def test_the_slicer_runs_without_core_dumps(tmp_path):
    # C858: a crashing slicer must never hand a core to the desktop's crash reporter
    import sys
    from aurora import prt_slice
    out = tmp_path / "limit.txt"
    code = f"import resource; open({str(out)!r}, 'w').write(str(resource.getrlimit(resource.RLIMIT_CORE)))"
    rc = prt_slice._run([sys.executable, "-c", code], 30, tmp_path / "log.txt")
    assert rc == 0 and out.read_text() == "(0, 0)"
