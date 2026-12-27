# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N189 F2–F3 «Progetta da foto»: the hole's diameter, the slot's sides and the pocket's depth measured on the mesh
(prt_design_check), the reviewer's verdict (prt_design_review, advisory), the fit-test slice laid flat, the slicer's
weight and a lighter version that keeps the fits (prt_design_fit). Stand-in models and slicer; OpenSCAD for real
when installed. Invented parts only."""
import shutil

import pytest

from aurora import prt_design, prt_design_check as chk, prt_design_fit as fit, prt_design_review as rev
from aurora import prt_design_scad as scad
from test_n189_f1_design import PLATE, Designer, photo, said

openscad = pytest.mark.skipif(not shutil.which("openscad"), reason="OpenSCAD not installed")

BLOCK = """w = 50; // block width
d = 30; // block depth
h = 10; // block height
$fn = 64;
difference() {
  cube([w, d, h]);
  translate([10, 15, -1]) cylinder(d = 5, h = h + 2);
  translate([25, 15, -1]) cylinder(d = 5, h = h + 2, $fn = 6);
  translate([36, 10, -1]) cube([4, 10, h + 2]);
  translate([10, 24, h - 3]) cylinder(d = 6, h = 4);
}
// CHECK size 50 30 10
// CHECK hole 5 z 10 15 5
// CHECK hole 5 z 25 15 5
// CHECK slot 4 10 z 38 15 5
// CHECK pocket 3 10 24
"""


def test_the_check_lines_are_read():
    got = chk.checks(BLOCK)
    assert [c["kind"] for c in got] == ["size", "hole", "hole", "slot", "pocket"]
    assert got[3] == {"kind": "slot", "w": 4.0, "l": 10.0, "axis": "z", "at": [38.0, 15.0]}
    assert got[4] == {"kind": "pocket", "depth": 3.0, "axis": "z", "at": [10.0, 24.0]}
    assert scad.checks is chk.checks and scad.verify is chk.verify          # still reachable where F1 had them


@openscad
def test_diameters_slots_and_pockets_are_measured(cfg, tmp_path):
    scad.build(BLOCK, tmp_path / "b")
    stl = tmp_path / "b" / "model.stl"
    got = chk.verify(stl, BLOCK)
    size, round_hole, hexagon, slot, pocket = got
    assert size["ok"] and round_hole["ok"] and abs(round_hole["measured"] - 5) < 0.05
    assert not hexagon["ok"] and 4.2 < hexagon["measured"] < 4.5                # 6 sides: 5·cos 30° ≈ 4.33
    assert slot["ok"] and slot["measured"] == pytest.approx([4, 10], abs=0.05)
    assert pocket["ok"] and abs(pocket["measured"] - 3) < 0.05
    wrong = (BLOCK.replace("CHECK hole 5 z 10 15 5", "CHECK hole 4 z 10 15 5")
             .replace("CHECK pocket 3 10 24", "CHECK pocket 5 10 24")
             .replace("CHECK slot 4 10 z 38 15 5", "CHECK slot 10 4 z 38 15 5"))
    got = chk.verify(stl, wrong)
    assert not got[1]["ok"] and "for 4" in got[1]["said"]
    assert got[3]["ok"]                                                        # the slot either way round
    assert not got[4]["ok"] and "3.00 mm deep measured for 5" == got[4]["said"]
    through = BLOCK.replace("CHECK pocket 3 10 24", "CHECK pocket 3 10 15")   # that point is the through hole
    assert "not a pocket" in chk.verify(stl, through)[4]["said"]


@openscad
def test_a_slot_open_on_a_side_and_a_wide_hole_are_told(cfg, tmp_path):
    notch = """difference() { cube([30, 20, 4]); translate([-1, 8, -1]) cube([11, 4, 6]);
  translate([20, 10, -1]) cylinder(d = 8, h = 6, $fn = 64); }
// CHECK size 30 20 4
// CHECK slot 4 10 z 4 10 2
// CHECK hole 5 z 20 10 2
"""
    scad.build(notch, tmp_path / "n")
    got = chk.verify(tmp_path / "n" / "model.stl", notch)
    assert "open on a side" in got[1]["said"] and not got[1]["ok"]
    assert not got[2]["ok"] and ("wider than said" in got[2]["said"] or "for 5" in got[2]["said"])


def test_the_reviewer_s_answer_is_read():
    r = rev.parse("VERDICT: differs\n- the hook is missing\n- the holes are 30 mm apart, not 25\nthanks")
    assert r == {"verdict": "differs", "points": ["the hook is missing", "the holes are 30 mm apart, not 25"]}
    assert rev.parse("VERDICT: matches\n- none") == {"verdict": "matches", "points": []}
    assert rev.parse("looks fine")["verdict"] == "unknown"


def test_the_reviewer_sees_the_photos_and_the_preview_and_words_without_photos():
    from PIL import Image
    import io
    buf = io.BytesIO()
    Image.new("RGBA", (32, 32), (0, 0, 0, 0)).save(buf, "PNG")
    llm = Designer(said(PLATE), seen="VERDICT: differs\n- a third hole is in the photo")
    got = rev.review(llm, [("photo 1", photo("JPEG"))], buf.getvalue(), measures="40 × 25", params=[
        {"name": "width", "value": 40, "note": ""}], checks=[{"ok": True, "what": "size", "said": "40 × 25 × 3"}],
        lang="it")
    assert got == {"verdict": "differs", "points": ["a third hole is in the photo"], "looked": 1}
    assert llm.looked == [["photo 1", "the designed part"]]
    words = Designer("VERDICT: matches")
    assert rev.review(words, [], buf.getvalue(), measures="m", params=[], checks=[], lang="en")["looked"] == 0
    assert "There are no photos" in words.asked[0][1] and "in English" in words.asked[0][1]


@openscad
def test_each_designed_version_is_reviewed_and_a_slice_is_cut_flat(cfg):
    d = prt_design.create(cfg, None, "piastra", "plate 40 × 25 × 3 mm, two 4.2 mm holes")
    prt_design.add_photo(cfg, None, d["id"], photo())
    llm = Designer(said(PLATE), seen="VERDICT: matches")
    rec = prt_design.generate(cfg, None, d["id"], llm, wait=True)
    v1 = rec["versions"][0]
    assert v1["review"]["verdict"] == "matches" and v1["review"]["looked"] == 1
    assert llm.looked == [["photo 1"], ["photo 1", "the designed part"]]          # read, then reviewed
    rec = prt_design.slice_version(cfg, None, d["id"], 1, "z", 0, 1.5)
    s = rec["versions"][1]
    assert s["by"] == "slice" and s["from"] == 1 and s["size_mm"] == [40.0, 25.0, 1.5]
    folder = prt_design._dir(cfg, None, d["id"]) / "v2"
    assert sorted(p.name for p in folder.iterdir()) == ["model.scad", "model.stl", "preview.png"]   # no source left
    rec = prt_design.slice_version(cfg, None, d["id"], 1, "x", 10, 2)
    assert rec["versions"][2]["size_mm"] == [3.0, 25.0, 2.0]                       # laid flat: x brought onto z
    with pytest.raises(prt_design.Invalid):
        prt_design.slice_version(cfg, None, d["id"], 2, "z", 0, 1)                 # not from a slice
    with pytest.raises(prt_design.Invalid):
        prt_design.slice_version(cfg, None, d["id"], 1, "z", 9, 1)                 # past the part
    with pytest.raises(prt_design.Invalid):
        prt_design.review_version(cfg, None, d["id"], 2, llm)
    assert "had these values: width = 40" in prt_design._asked(prt_design.get(cfg, None, d["id"]), "x")
    assert "z 0–1.5 mm" not in prt_design._asked(prt_design.get(cfg, None, d["id"]), "x")   # a slice is no correction
    llm.seen = "VERDICT: differs\n- the holes look too close to the edge"
    rec = prt_design.review_version(cfg, None, d["id"], 1, llm)
    assert rec["versions"][0]["review"]["points"] == ["the holes look too close to the edge"]


@openscad
def test_weighed_then_lighter_with_the_fits_kept(cfg, monkeypatch):
    from aurora import prt_slice
    sliced = []
    monkeypatch.setattr(prt_slice, "presets", lambda c: {"0.4": {"process": ["0.12mm Fine", "0.20mm Standard @X"],
                                                                  "filament": ["Generic PETG", "Generic PLA"],
                                                                  "machine": "m"}})

    def fake(c, models, nozzle, process, filaments, *, out, **kw):
        sliced.append((models[0].parent.name, nozzle, process, filaments))
        out.mkdir(parents=True, exist_ok=True)
        g = 10.0 if len(sliced) == 1 else 7.0
        return {"plates": [{"gcode": out / "p.gcode", "stats": {"weight_g": g, "time_s": 3720}}], "warnings": [],
                "seconds": 1}
    monkeypatch.setattr(prt_slice, "slice_models", fake)
    d = prt_design.create(cfg, None, "leggera", "plate 40 × 25 × 3 mm")
    llm = Designer(said(PLATE), "VERDICT: matches", said(PLATE.replace("thick = 3;", "thick = 3; // still")))
    prt_design.generate(cfg, None, d["id"], llm, wait=True)
    with pytest.raises(prt_design.Invalid):
        prt_design.lighten(cfg, None, d["id"], 1, llm, pct=90)
    rec = prt_design.lighten(cfg, None, d["id"], 1, llm, pct=30, wait=True)
    assert sliced[0] == ("v1", "0.4", "0.20mm Standard @X", ["Generic PLA"])     # the defaults picked
    v1, v2 = rec["versions"]
    assert v1["weight"]["weight_g"] == 10.0 and v2["weight"]["weight_g"] == 7.0
    assert v2["lighter"] == {"pct": 30, "from": 1, "weight_g": 10.0} and sliced[-1][0] == "v2"
    assert sliced[1][0] == "v2.try1" and v2["checks"][-1]["ok"] and v2["checks"][-1]["said"] == "7 g"   # C1157
    asked = next(u for _, u in reversed(llm.asked) if "LIGHTER" in u)
    assert "LIGHTER" in asked and "10 g, 1 h 02 min" in asked and "// CHECK hole 4.2 z 35 12.5 1.5" in asked
    assert not list(prt_design._dir(cfg, None, d["id"]).glob(".weigh*"))          # the slicer's files gone
    with pytest.raises(prt_design.Invalid, match="last whole version"):
        prt_design.lighten(cfg, None, d["id"], 1, llm)


@pytest.mark.parametrize("bad", ['import/**/("/etc/x.stl");', 'surface/**/(file = "x.png");', 'import //\n("x.stl");',
                                 'include /*x*/ <f.scad>', 'use/**/<f.scad>', 'x = "/*"; import("f.stl"); y = "*/";'])
def test_a_comment_does_not_hide_a_file_read(bad):
    """C1151 (audit 28 Dec): OpenSCAD reads `import/**/(…)` as an import; the check missed it."""
    with pytest.raises(scad.Refused, match="reads files"):
        scad.check(bad)


def test_words_in_comments_and_strings_are_not_refused():
    assert scad.check('// use M3 screws; the import of the old part is not needed\nlabel = "a//b /* c";\ncube(1);')


@openscad
def test_a_flood_of_messages_or_a_huge_part_is_stopped(cfg, tmp_path, monkeypatch):
    """C1152/C1153 (audit 28 Dec): OpenSCAD's messages were read whole into the API, the STL had no size limit."""
    monkeypatch.setattr(scad, "MOST_OUTPUT", 2**20)
    flood = 'function s(n) = n == 0 ? "x" : str(s(n - 1), s(n - 1));\nfor (i = [0:400]) echo(s(14));\ncube(1);\n'
    with pytest.raises(scad.Refused):
        scad.build(flood, tmp_path / "f")
    with pytest.raises(scad.Refused):
        scad.build("sphere(10, $fn = 300);\n", tmp_path / "s")
    assert scad.build(PLATE, tmp_path / "ok")["size_mm"] == [40.0, 25.0, 3.0]


@openscad
def test_two_builds_never_take_the_same_version(cfg):
    """C1156 (audit 28 Dec): a hand change and a slice at once took the same number; a refused one gives it back."""
    d = prt_design.create(cfg, None, "doppia", "plate")
    prt_design.generate(cfg, None, d["id"], Designer(said(PLATE), "VERDICT: matches"), wait=True)
    _, _, n = prt_design._start(cfg, None, d["id"])
    assert n == 2 and prt_design.get(cfg, None, d["id"])["state"] == "working"
    with pytest.raises(prt_design.Invalid, match="already"):
        prt_design.set_params(cfg, None, d["id"], 1, {"width": 50})
    prt_design._release(prt_design._dir(cfg, None, d["id"]), n)
    with pytest.raises(scad.Refused):
        prt_design.set_params(cfg, None, d["id"], 1, {"nope": 1})
    rec = prt_design.get(cfg, None, d["id"])
    assert rec["state"] == "ready" and len(rec["versions"]) == 1
    assert prt_design.set_params(cfg, None, d["id"], 1, {"width": 50})["versions"][-1]["n"] == 2


@openscad
def test_a_lighter_try_that_drops_a_check_or_weighs_more_is_not_verified(cfg, monkeypatch):
    """C1157 (live, 28 Dec): the local model dropped a slot and a pocket WITH their CHECK lines and passed, heavier."""
    from aurora import prt_slice
    monkeypatch.setattr(prt_slice, "presets", lambda c: {"0.4": {"process": ["0.20mm Standard"],
                                                                  "filament": ["Generic PLA"], "machine": "m"}})

    def fake(c, models, nozzle, process, filaments, *, out, **kw):
        out.mkdir(parents=True, exist_ok=True)
        return {"plates": [{"gcode": out / "p.gcode", "stats": {"weight_g": 10.0, "time_s": 600}}], "warnings": [],
                "seconds": 1}
    monkeypatch.setattr(prt_slice, "slice_models", fake)
    d = prt_design.create(cfg, None, "pesante", "plate 40 × 25 × 3 mm")
    dropped = PLATE.replace("// CHECK hole 4.2 z 35 12.5 1.5\n", "").replace("for (x = [5, width - 5])", "for (x = [5])")
    llm = Designer(said(PLATE), "VERDICT: matches", said(dropped))
    prt_design.generate(cfg, None, d["id"], llm, wait=True)
    rec = prt_design.lighten(cfg, None, d["id"], 1, llm, pct=30, wait=True)
    v2 = rec["versions"][1]
    assert v2["verified"] is False and v2["tries"] == 3
    bad = [c["what"] for c in v2["checks"] if not c["ok"]]
    assert any("x 35" in w for w in bad) and any(w.startswith("lighter: at most 8.5 g") for w in bad)
