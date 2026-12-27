# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The 3D models' trash (prt_trash; owner, 27 Dec): a model or a design moved, never deleted, into the user's own
`3d_models/.trash/`; back where it was with «Ripristina» (a «-2» name when the place was taken, the licence
following its model); gone only with «Elimina per sempre»; a design being worked on stays. Invented boxes only."""
import json

import pytest

from aurora import prt_design, prt_library, prt_trash
from test_prj_print import _box


def put(cfg, name, lic=None):
    inc = prt_library.Incoming(cfg, None, name, lic or {"kind": "cc0"})
    inc.write(_box("b", 10, 10, 10).encode())
    return inc.commit()


def names(cfg):
    return sorted(m["rel"] for m in prt_library.items(cfg, None))


def test_a_model_in_its_own_folder_goes_whole_and_comes_back_whole(cfg):
    it = put(cfg, "gancio.stl")
    root = prt_library.folder(cfg, None)
    meta = prt_trash.model(cfg, None, it["id"])
    assert meta["moved"] == ["gancio"] and meta["kind"] == "model" and names(cfg) == []
    box = root / ".trash" / meta["id"]
    assert (box / "gancio" / "gancio.stl").is_file() and (box / "gancio" / "licence.json").is_file()
    assert [x["id"] for x in prt_trash.items(cfg, None)] == [meta["id"]]
    back = prt_trash.restore(cfg, None, meta["id"])
    assert back["restored"] == ["gancio"] and names(cfg) == ["gancio/gancio.stl"]
    assert prt_library.items(cfg, None)[0]["licence"]["kind"] == "cc0" and not box.exists()
    assert prt_trash.items(cfg, None) == []


def test_a_file_beside_others_goes_alone_with_its_licence_and_follows_a_new_name(cfg):
    root = prt_library.ensure(cfg, None)
    (root / "sciolto.stl").write_text(_box("s", 5, 5, 5))
    (root / "sciolto.stl.licence.json").write_text(json.dumps({"kind": "cc-by", "author": "Ada"}))
    (root / "coppia").mkdir()
    for n in ("a.stl", "b.stl"):
        (root / "coppia" / n).write_text(_box(n, 5, 5, 5))
    by = {m["rel"]: m["id"] for m in prt_library.items(cfg, None)}
    one = prt_trash.model(cfg, None, by["sciolto.stl"])
    assert one["moved"] == ["sciolto.stl", "sciolto.stl.licence.json"] and not (root / "sciolto.stl").exists()
    two = prt_trash.model(cfg, None, by["coppia/a.stl"])
    assert two["moved"] == ["a.stl"] and (root / "coppia" / "b.stl").is_file()           # the other stays
    (root / "sciolto.stl").write_text(_box("n", 6, 6, 6))                                # the place taken meanwhile
    back = prt_trash.restore(cfg, None, one["id"])
    assert back["restored"] == ["sciolto-2.stl", "sciolto-2.stl.licence.json"]
    assert json.loads((root / "sciolto-2.stl.licence.json").read_text())["author"] == "Ada"
    prt_trash.restore(cfg, None, two["id"])
    assert names(cfg) == ["coppia/a.stl", "coppia/b.stl", "sciolto-2.stl", "sciolto.stl"]


def test_a_design_goes_with_its_photos_and_versions_not_while_it_is_worked_on(cfg):
    d = prt_design.create(cfg, None, "staffa", "40 × 25")
    meta = prt_trash.design(cfg, None, d["id"])
    assert meta["kind"] == "design" and prt_design.items(cfg, None) == []
    with pytest.raises(KeyError):
        prt_design.get(cfg, None, d["id"])
    prt_trash.restore(cfg, None, meta["id"])
    assert [x["id"] for x in prt_design.items(cfg, None)] == [d["id"]]
    dd = prt_library.folder(cfg, None) / ".designs" / d["id"]
    rec = json.loads((dd / "design.json").read_text()) | {"state": "working", "since": 10**10}
    (dd / "design.json").write_text(json.dumps(rec))
    with pytest.raises(prt_library.Invalid, match="working"):
        prt_trash.design(cfg, None, d["id"])


def test_only_a_click_on_delete_forever_deletes_and_ids_are_checked(cfg):
    it = put(cfg, "via.stl")
    meta = prt_trash.model(cfg, None, it["id"])
    assert prt_trash.purge(cfg, None, meta["id"])["purged"] is True
    assert prt_trash.items(cfg, None) == [] and names(cfg) == []
    for bad in ("../x", "0" * 12, meta["id"]):
        with pytest.raises(KeyError):
            prt_trash.restore(cfg, None, bad)
        with pytest.raises(KeyError):
            prt_trash.purge(cfg, None, bad)
    with pytest.raises(KeyError):
        prt_trash.model(cfg, None, "0" * 12)


def test_a_folder_with_a_subfolder_keeps_it_and_what_goes_along_is_named(cfg):
    """C1154 (audit 28 Dec): trashing one model moved its whole folder, a subfolder's models and notes with it."""
    it = put(cfg, "staffa.stl")
    root = prt_library.folder(cfg, None)
    (root / "staffa" / "note.txt").write_text("viti M3")
    meta = prt_trash.model(cfg, None, it["id"])
    assert meta["moved"] == ["staffa"] and meta["files"] == ["licence.json", "note.txt"]   # shown in the trash
    prt_trash.restore(cfg, None, meta["id"])
    (root / "staffa" / "vecchie").mkdir()
    (root / "staffa" / "vecchie" / "v1.stl").write_text(_box("o", 5, 5, 5))
    it = next(m for m in prt_library.items(cfg, None) if m["rel"] == "staffa/staffa.stl")
    meta = prt_trash.model(cfg, None, it["id"])
    assert meta["moved"] == ["staffa.stl", "staffa.stl.licence.json"] or meta["moved"][0] == "staffa.stl"
    assert (root / "staffa" / "vecchie" / "v1.stl").is_file() and (root / "staffa" / "note.txt").is_file()


def test_a_record_that_names_a_path_is_never_restored(cfg):
    """C1155 (audit 28 Dec): the names in .trashed.json were trusted; one written by hand could move another
    user's file."""
    it = put(cfg, "perno.stl")
    meta = prt_trash.model(cfg, None, it["id"])
    box = prt_library.folder(cfg, None) / ".trash" / meta["id"]
    for bad in (["../../../altro/3d_models/x"], ["a/b"], [".."]):
        (box / ".trashed.json").write_text(json.dumps(meta | {"moved": bad}))
        with pytest.raises(prt_library.Invalid):
            prt_trash.restore(cfg, None, meta["id"])
    (box / ".trashed.json").write_text(json.dumps(meta | {"kind": "design", "rel": ".designs/x", "moved": ["perno"]}))
    with pytest.raises(prt_library.Invalid):
        prt_trash.restore(cfg, None, meta["id"])
