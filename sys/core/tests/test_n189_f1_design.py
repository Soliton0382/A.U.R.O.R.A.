# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N189 F1 «Progetta da foto» (prt_design, prt_design_scad): the code that reads files refused, the named dimensions
read and changed, the photos kept without their EXIF, the designer's versions kept (one repair round on OpenSCAD's
refusal, a half version never kept), a dimension changed by hand, a version into the models folder with the licence
«own». A stand-in designer (no model); OpenSCAD for real when installed. Invented parts only (a plate with holes)."""
import io
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from aurora import prt_design, prt_design_scad as scad, prt_library

PLATE = """width = 40; // plate width (mm)
depth = 25; // plate depth (mm)
thick = 3; // ASSUMED thickness (mm)
hole = 4.2; // screw hole diameter
$fn = 32;
difference() {
  cube([width, depth, thick]);
  for (x = [5, width - 5]) translate([x, depth / 2, -1]) cylinder(d = hole, h = thick + 2);
}
// CHECK size 40 25 3
// CHECK hole 4.2 z 5 12.5 1.5
// CHECK hole 4.2 z 35 12.5 1.5
"""
PEGS = PLATE.replace("difference() {", "union() {")          # C1149: the cutters left beside the body
openscad = pytest.mark.skipif(not shutil.which("openscad"), reason="OpenSCAD not installed")


class Designer:
    """The local model's stand-in: answers in turn, records what it was asked."""

    def __init__(self, *answers, seen="photo 1: a plate; caliper reads 40.0 mm"):
        self.answers, self.asked, self.looked, self.seen = list(answers), [], [], seen

    def complete(self, system, user, max_tokens, think=False):
        self.asked.append((system, user))
        return SimpleNamespace(answer=self.answers.pop(0) if len(self.answers) > 1 else self.answers[0])

    def see_many(self, frames, instruction, max_tokens=1600):
        self.looked.append([label for label, _ in frames])
        if isinstance(self.seen, Exception):
            raise self.seen
        return self.seen


def said(code, notes="- thickness assumed 3 mm"):
    return f"{notes}\n```openscad\n{code}```\n"


def photo(fmt="PNG", size=(64, 48), gps=False) -> bytes:
    from PIL import Image
    im = Image.new("RGB", size, (200, 120, 40))
    buf = io.BytesIO()
    if gps:
        exif = Image.Exif()
        exif[0x0112] = 6                               # orientation: rotated 90°
        exif[0x8825] = {2: (45.0, 30.0, 0.0)}          # a GPS latitude
        im.save(buf, fmt, exif=exif)
    else:
        im.save(buf, fmt)
    return buf.getvalue()


@pytest.mark.parametrize("bad", ['include <x.scad>', 'use <MCAD/gears.scad>\ncube(1);', 'import("/etc/x.stl");',
                                 'surface(file = "/etc/passwd");', 'import ("a.stl");'])
def test_code_that_reads_files_is_refused(bad):
    with pytest.raises(scad.Refused, match="reads files"):
        scad.check(bad)


def test_plain_code_passes_and_too_long_or_empty_does_not():
    assert scad.check(PLATE).endswith("z 35 12.5 1.5\n")
    with pytest.raises(scad.Refused):
        scad.check("  ")
    with pytest.raises(scad.Refused, match="at most"):
        scad.check("cube(1);\n" * 6000)


def test_the_named_dimensions_are_read_and_changed_one_by_one():
    ps = scad.params(PLATE)
    assert [p["name"] for p in ps] == ["width", "depth", "thick", "hole"]       # $fn is not a dimension
    assert ps[2] == {"name": "thick", "value": 3.0, "note": "ASSUMED thickness (mm)"}
    code = scad.with_params(PLATE, {"width": 50, "hole": "4.5"})
    assert "width = 50; // plate width (mm)" in code and "hole = 4.5; // screw hole diameter" in code
    assert "depth = 25;" in code and code.count("width") == PLATE.count("width")
    with pytest.raises(scad.Refused, match="no dimension"):
        scad.with_params(PLATE, {"length": 3})
    for v in ("x", float("nan"), 1e6):
        with pytest.raises(scad.Refused):
            scad.with_params(PLATE, {"width": v})


def test_the_reply_gives_the_last_block_and_the_notes_before_it():
    notes, code = scad.reply("- a\n```openscad\ncube(1);\n```\nthen\n```openscad\ncube(2);\n```")
    assert code == "cube(2);\n" and notes.startswith("- a")
    with pytest.raises(scad.Refused, match="no ```openscad"):
        scad.reply("cube(1);")


def test_a_photo_is_kept_upright_as_jpeg_without_its_exif(cfg):
    from PIL import Image
    d = prt_design.create(cfg, None, "staffa", "plate 40 × 25")
    rec = prt_design.add_photo(cfg, None, d["id"], photo("JPEG", gps=True))
    kept = prt_design.file(cfg, None, d["id"], "photo", rec["photos"][0]["n"])
    with Image.open(kept) as im:
        assert im.format == "JPEG" and im.size == (48, 64)                     # turned by its orientation
        assert not im.getexif() and "exif" not in im.info
    with pytest.raises(prt_library.Invalid, match="photo Aurora can read"):
        prt_design.add_photo(cfg, None, d["id"], b"GIF89a not really")
    with pytest.raises(prt_library.Invalid, match="megapixels"):
        prt_design.add_photo(cfg, None, d["id"], photo("PNG", size=(8000, 8000)))


def test_designs_live_hidden_in_the_models_folder_and_ids_are_checked(cfg):
    d = prt_design.create(cfg, None, "gancio", "")
    root = prt_library.folder(cfg, None)
    assert (root / ".designs" / d["id"] / "design.json").is_file()
    assert prt_library.items(cfg, None) == []                                  # never listed as a model
    assert [x["id"] for x in prt_design.items(cfg, None)] == [d["id"]]
    for bad in ("../x", "0" * 12, "ABCDEF123456"):
        with pytest.raises(KeyError):
            prt_design.get(cfg, None, bad)
    with pytest.raises(KeyError):
        prt_design.file(cfg, None, d["id"], "../design.json", 1)
    with pytest.raises(prt_library.Invalid):
        prt_design.create(cfg, None, "  ", "")


@openscad
def test_versions_by_the_designer_by_hand_and_by_a_correction(cfg):
    d = prt_design.create(cfg, None, "staffa", "plate 40 × 25 mm, two 4.2 mm holes")
    prt_design.add_photo(cfg, None, d["id"], photo())
    llm = Designer(said(PLATE), said(PLATE.replace("hole = 4.2;", "hole = 4.6;").replace("CHECK hole 4.2", "CHECK hole 4.6"),
                                              "- holes widened"))
    rec = prt_design.generate(cfg, None, d["id"], llm, wait=True)
    assert rec["state"] == "ready" and llm.looked == [["photo 1"], ["photo 1", "the designed part"]]   # F2
    v1 = rec["versions"][0]
    assert v1["n"] == 1 and v1["by"] == "designer" and v1["size_mm"] == [40.0, 25.0, 3.0]
    assert "caliper reads 40.0" in v1["reading"] and "caliper reads 40.0" in llm.asked[0][1]
    assert [p["name"] for p in v1["params"]] == ["width", "depth", "thick", "hole"]
    for what in ("stl", "preview", "scad"):
        assert prt_design.file(cfg, None, d["id"], what, 1).stat().st_size > 100
    v1dir = prt_library.folder(cfg, None) / ".designs" / d["id"] / "v1"
    assert sorted(p.name for p in v1dir.iterdir()) == ["model.scad", "model.stl", "preview.png"]   # nothing else
    rec = prt_design.set_params(cfg, None, d["id"], 1, {"width": 60})
    v2 = rec["versions"][1]
    assert v2["by"] == "hand" and v2["from"] == 1 and v2["size_mm"] == [60.0, 25.0, 3.0]
    with pytest.raises(prt_library.Invalid, match="what to change"):
        prt_design.generate(cfg, None, d["id"], llm, wait=True)
    rec = prt_design.generate(cfg, None, d["id"], llm, request="holes 0.4 mm wider", wait=True)
    system, user = llm.asked[1]
    assert "had these values: width = 60" in user and "1. width = 60\n2. holes 0.4 mm wider" in user
    assert "current file" not in user and "```openscad" not in user                          # C1149: never the old file
    assert [x for x in llm.looked if x == ["photo 1"]] == [["photo 1"]]       # the photos read once (F2: then reviewed)
    assert [v["n"] for v in rec["versions"]] == [1, 2, 3] and rec["versions"][2]["params"][3]["value"] == 4.6
    assert rec["versions"][2]["verified"] is True and rec["versions"][2]["designer"] == "local"
    model = prt_design.to_library(cfg, None, d["id"], 3)
    listed = {m["id"]: m for m in prt_library.items(cfg, None)}
    assert model["name"] == "staffa-v3.stl" and listed[model["id"]]["licence"]["kind"] == "own"
    assert listed[model["id"]]["licence"]["commercial"] is True


@openscad
def test_one_repair_round_then_a_failure_keeps_no_half_version(cfg):
    d = prt_design.create(cfg, None, "rotto", "a plate")
    llm = Designer(said("cube([10, 10"), said(PLATE))
    rec = prt_design.generate(cfg, None, d["id"], llm, wait=True)
    assert rec["state"] == "ready" and rec["versions"][0].get("repaired")
    assert "OpenSCAD refused it" in llm.asked[1][1]
    d2 = prt_design.create(cfg, None, "rotto2", "a plate")
    rec = prt_design.generate(cfg, None, d2["id"], Designer(said("cube([1"), said("import(\"x.stl\");")), wait=True)
    assert rec["state"] == "failed" and "reads files" in rec["error"] and rec["versions"] == []
    assert not (prt_library.folder(cfg, None) / ".designs" / d2["id"] / "v1").exists()


@openscad
def test_photos_that_cannot_be_read_leave_the_written_measures(cfg):
    d = prt_design.create(cfg, None, "senza-vista", "plate 40 × 25 mm")
    prt_design.add_photo(cfg, None, d["id"], photo())
    rec = prt_design.generate(cfg, None, d["id"], Designer(said(PLATE), seen=RuntimeError("no projector")), wait=True)
    assert rec["state"] == "ready" and "could not be read" in rec["versions"][0]["reading"], rec.get("error")


@openscad
def test_the_designs_through_the_api_are_each_user_s_own(tmp_path):
    import json
    import os
    import subprocess
    import sys
    from pathlib import Path
    from conftest import write_env
    here = Path(__file__).resolve().parent
    env = write_env(tmp_path)
    keep = {k: os.environ[k] for k in ("SYSTEMROOT",) if k in os.environ}
    r = subprocess.run([sys.executable, str(here / "api_design.py"), str(tmp_path)], capture_output=True, text=True,
                       timeout=240, env={**keep, "PATH": "/usr/bin:/bin", "AURORA_ENV_FILE": str(env)})
    assert r.returncode == 0, r.stderr[-3000:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["create"] == 200 and out["photo"] == 200 and out["generate"] == 200 and out["where"]
    assert out["state"] == "ready", out["error"]
    assert out["sizes"] == [[40.0, 25.0, 3.0]]
    assert out["preview"] == [200, "image/png", True] and out["photo_get"] == [200, "image/jpeg"]
    assert out["params"] == 200 and out["params_bad"] == 422 and out["lib"] == 200
    assert out["models"] == [["staffa-v2.stl", "own"]]
    assert out["guest_list"] == [] and out["guest_photo"] == 404 and out["guest_get"] == 404
    assert out["guest_file"] == 404 and out["guest_generate"] == 404 and out["guest_lib"] == 404
    assert out["bad_what"] == 404
    assert out["slice"] == [200, [40.0, 25.0, 1.0]] and out["slice_bad"] == 422                # F3
    assert out["guest_slice"] == out["guest_review"] == out["guest_weigh"] == out["guest_lighten"] == 404
    assert out["guest_trash_model"] == 404 and out["guest_trash_design"] == 404 and out["guest_trash"] == []
    assert out["trash"] == ["design", "model"] and out["guest_restore"] == 404 and out["guest_purge"] == 404
    assert out["restore"] == 200 and out["purge"] == 200 and out["after"] == [0, 1, []]


@openscad
def test_the_cage_hides_every_file_outside_the_version_even_past_the_check(cfg, tmp_path, monkeypatch):
    from aurora import plg_sandbox
    if not plg_sandbox.bwrap() or scad._cage(tmp_path, cfg) is None:
        pytest.skip("no cage starts here")
    secret = tmp_path / "secret.stl"
    scad.build(PLATE, tmp_path / "made")
    secret.write_bytes((tmp_path / "made" / "model.stl").read_bytes())     # a real STL, outside the version
    monkeypatch.setattr(scad, "check", lambda code: code)                   # as if the check had missed it
    with pytest.raises(scad.Refused):
        scad.build(f'import("{secret}");\n', tmp_path / "v9", cfg)
    assert scad.build(PLATE, tmp_path / "v10", cfg)["caged"] is True
    monkeypatch.setattr(scad, "_cage", lambda folder, cfg=None: None)       # the same read without the cage
    assert scad.build(f'import("{secret}");\n', tmp_path / "v11", cfg)["size_mm"] == [40.0, 25.0, 3.0]


def test_the_language_is_named_and_holes_are_asked_subtracted():
    """C1148: «in it» came back in English (live, 27 Dec); the first live part had its holes as pegs."""
    assert scad.language("it") == "Italian" and scad.language("en-US") == "English" and scad.language("") == "English"
    llm = Designer(said(PLATE))
    with pytest.raises(OSError):                                            # asked, then the folder fails
        scad.design(llm, Path("/proc/none/x"), measures="m", reading="", lang="it")
    system = llm.asked[0][0]
    assert "in Italian" in system and "SUBTRACTED" in system and "{lang}" not in system


@openscad
def test_the_check_finds_pegs_where_holes_were_declared(cfg, tmp_path):
    scad.build(PEGS, tmp_path / "p")
    got = scad.verify(tmp_path / "p" / "model.stl", PEGS)
    assert [c["ok"] for c in got] == [False, False, False]                  # 5 mm tall, both holes filled
    assert "z 5.0 for 3" in got[0]["said"] and "not a hole" in got[1]["said"]
    scad.build(PLATE, tmp_path / "h")
    assert all(c["ok"] for c in scad.verify(tmp_path / "h" / "model.stl", PLATE))
    bare = PLATE.split("// CHECK")[0]
    assert scad.verify(tmp_path / "h" / "model.stl", bare) == [{"what": "size", "ok": False,
                                                                 "said": "no «// CHECK size X Y Z» line"}]
    off = PLATE.replace("CHECK hole 4.2 z 35 12.5 1.5", "CHECK hole 4.2 z 80 12.5 1.5")
    assert scad.verify(tmp_path / "h" / "model.stl", off)[2]["said"] == "outside the part"


@openscad
def test_three_local_tries_then_the_cloud_and_never_a_photo_to_it(cfg):
    d = prt_design.create(cfg, None, "spine", "plate 40 × 25 × 3 mm, two 4.2 mm holes")
    prt_design.add_photo(cfg, None, d["id"], photo())
    local, cloud = Designer(said(PEGS)), Designer(said(PLATE))
    rec = prt_design.generate(cfg, None, d["id"], local, wait=True, cloud=cloud)
    v = rec["versions"][0]
    assert v["verified"] is True and v["designer"] == "cloud" and v["tries"] == 4
    assert len(local.asked) == 3 and "not a hole" in local.asked[1][1] and "not a hole" in cloud.asked[0][1]
    assert cloud.looked == [] and "caliper reads 40.0" in cloud.asked[0][1]  # the photos only as words
    vdir = prt_library.folder(cfg, None) / ".designs" / d["id"]
    assert sorted(p.name for p in vdir.iterdir()) == ["design.json", "photos", "v1"]   # no try left behind


@openscad
def test_with_no_try_right_the_fewest_failures_is_kept_not_verified(cfg):
    d = prt_design.create(cfg, None, "spine2", "plate")
    rec = prt_design.generate(cfg, None, d["id"], Designer(said(PEGS)), wait=True)
    v = rec["versions"][0]
    assert rec["state"] == "ready" and v["verified"] is False and v["tries"] == 3
    assert [c["ok"] for c in v["checks"]] == [False, False, False]
