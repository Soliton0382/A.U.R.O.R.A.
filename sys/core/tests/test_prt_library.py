# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N180 §13 D1, D3: each user's 3D models folder (prt_library) and «Preparo e stampo?» (prt_library_job), with the
stand-in slicer and the fake printer on 127.0.0.1 (no real printer, nothing printed). The folder is skipped by the
backup, a model keeps the licence the user said beside it, new files are told once, the print is only asked through
the Approvals card with the licence on it. Invented models only (boxes)."""
import hashlib
import io
import json
import stat
import time
import zipfile

import pytest

from aurora import prt_driver, prt_library, prt_library_job, prt_net, prt_spools, prt_store, sys_backup
from aurora.sys_approvals import Approvals
from fake_printer import FakePrinter
from test_printers_slice import STD, use_fake
from test_prj_print import _box

CODE = "code-of-the-test-7730"


def put(cfg, name, data, lic=None):
    inc = prt_library.Incoming(cfg, None, name, lic)
    inc.write(data)
    return inc.commit()


def threemf() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("3D/3dmodel.model", "<model/>")
    return buf.getvalue()


def test_the_marker_is_the_backup_s_own_and_the_folder_is_skipped(cfg):
    assert prt_library.NOBACKUP == sys_backup.NOBACKUP
    it = put(cfg, "cubo.stl", _box("c", 20, 20, 20).encode(), {"kind": "personal"})
    d = prt_library.folder(cfg, None)
    assert d == cfg.root / "usr" / "3d_models" and (d / prt_library.NOBACKUP).is_file()
    (cfg.root / "usr" / "notes").mkdir(parents=True, exist_ok=True)
    (cfg.root / "usr" / "notes" / "a.md").write_text("kept")
    skipped: dict = {}
    kept = [rel for rel, _ in sys_backup.files(cfg, skipped)]
    assert "usr/notes/a.md" in kept
    assert not [r for r in kept if "3d_models" in r]
    assert str(d.resolve()) in skipped["folders"]
    assert it["rel"] == "cubo/cubo.stl"


def test_a_model_and_its_licence_beside_it(cfg):
    it = put(cfg, "Vaso a spirale.3mf", threemf(),
             {"kind": "cc-by-nc", "source": "https://library.example/models/1", "author": "Ada"})
    f = prt_library.folder(cfg, None) / it["rel"]
    lic = json.loads((f.parent / "licence.json").read_text())
    assert lic["kind"] == "cc-by-nc" and not lic["commercial"] and lic["said_by"] == "user" and lic["author"] == "Ada"
    assert stat.S_IMODE(f.stat().st_mode) == 0o664 and stat.S_IMODE((f.parent / "licence.json").stat().st_mode) == 0o664
    again = put(cfg, "Vaso a spirale.3mf", threemf())            # same name: a folder of its own, nothing overwritten
    assert again["rel"] == "Vaso-a-spirale-2/Vaso a spirale.3mf"
    assert [i["licence"]["kind"] for i in prt_library.items(cfg, None)] in (["unknown", "cc-by-nc"], ["cc-by-nc", "unknown"])
    assert "CC-BY-NC" in prt_library_job.licence_line(lic) and "Ada" in prt_library_job.licence_line(lic)
    assert "unknown" in prt_library_job.licence_line(None) or "sconosciuta" in prt_library_job.licence_line(None)


@pytest.mark.parametrize("name,data,lic", [
    ("virus.exe", b"x", None), (".nascosto.stl", b"x", None), ("../fuori.stl", b"solid", None),
    ("finto.3mf", b"not a zip", None), ("vuoto.stl", b"", None),
    ("ok.stl", b"solid", {"kind": "rubata"}), ("ok.stl", b"solid", {"source": "http://plain.example/x"}),
])
def test_what_is_refused(cfg, name, data, lic):
    with pytest.raises(prt_library.Invalid):
        put(cfg, name, data, lic)
    d = prt_library.folder(cfg, None)
    assert not [p for p in d.rglob("*") if p.is_file() and p.name != prt_library.NOBACKUP]   # nothing left behind


def test_a_file_too_large_stops_and_leaves_nothing(cfg, monkeypatch):
    monkeypatch.setattr(prt_library, "LIMIT", 10)
    inc = prt_library.Incoming(cfg, None, "grande.stl")
    with pytest.raises(prt_library.Invalid):
        inc.write(b"x" * 11)
    assert not list(prt_library.folder(cfg, None).glob(".*.part"))


def test_a_file_put_by_hand_is_listed_and_told_once(cfg):
    assert prt_library.fresh(cfg, None) == []                  # no folder: nothing told, nothing written
    d = prt_library.ensure(cfg, None)
    (d / "a-mano.stl").write_text(_box("m", 10, 10, 10))
    (d / ".jobs").mkdir()
    (d / "note.txt").write_text("not a model")
    new = prt_library.fresh(cfg, None)
    assert [i["name"] for i in new] == ["a-mano.stl"] and new[0]["licence"] is None
    assert prt_library.fresh(cfg, None) == []                  # told once
    it = prt_library.set_licence(cfg, None, new[0]["id"], {"kind": "cc0"})
    assert it["licence"]["kind"] == "cc0" and (d / "a-mano.stl.licence.json").is_file()
    put(cfg, "secondo.stl", _box("s", 5, 5, 5).encode())
    assert [i["name"] for i in prt_library.fresh(cfg, None)] == ["secondo.stl"]
    with pytest.raises(KeyError):
        prt_library.get(cfg, None, "0123456789ab")
    with pytest.raises(KeyError):
        prt_library.get(cfg, None, "../../etc")


def test_prepare_then_print_only_through_the_approval(cfg, tmp_path, monkeypatch):
    from aurora import prt_actions                              # its logger wants the test's configuration
    use_fake(cfg, tmp_path)
    it = put(cfg, "gancio.stl", _box("g", 30, 10, 5).encode(),
             {"kind": "personal", "source": "https://library.example/models/7", "author": "Bea"})
    fake = FakePrinter(code=CODE, tick=10.0).start()
    monkeypatch.setattr(prt_net, "LOOPBACK_FOR_TESTS", True)
    monkeypatch.setitem(prt_driver.PORTS, "lan_mqtt", dict(fake.ports))
    try:
        rec = prt_store.save(cfg, None, {"name": "Officina", "driver": "lan_mqtt", "address": "127.0.0.1", "code": CODE})
        sp = prt_spools.save(cfg, None, {"material": "PLA", "colour": "verde", "profile": "Test PLA", "remaining_g": 500,
                                         "slot": 2, "printer": rec["id"]})
        with pytest.raises(prt_library_job.Invalid):
            prt_library_job.make(cfg, None, it["id"], {"nozzle": "0.4", "process": STD, "spools": []})
        with pytest.raises(prt_spools.Invalid):
            prt_library_job.make(cfg, None, it["id"], {"nozzle": "0.4", "process": STD, "spools": ["not-mine"]})
        job = prt_library_job.make(cfg, None, it["id"], {"nozzle": "0.4", "process": STD, "spools": [sp["id"]]})
        d = prt_library.folder(cfg, None) / prt_library.JOBS / job["id"]
        assert (d / "job.json").is_file() and len(job["plates"]) == 1 and job["licence"]["kind"] == "personal"
        assert [i["name"] for i in prt_library.items(cfg, None)] == ["gancio.stl"]     # the jobs are not models
        out = prt_library_job.send(cfg, None, job["id"], rec["id"])
        p = job["plates"][0]
        assert hashlib.md5(fake.stored[p["file"]]).hexdigest() == hashlib.md5((d / p["gcode"]).read_bytes()).hexdigest()
        time.sleep(0.3)
        assert fake.methods.count(1020) == 0                                # nothing started before the approval
        item = Approvals(cfg).get(out["approval"])
        assert item["kind"] == "printer_start" and item["status"] == "pending"
        assert "Bea" in item["preview"]["job"]["licence"] and item["preview"]["job"]["model"] == "gancio.stl"
        assert item["action"]["slot_map"] == [{"t": 0, "tray_id": 1, "canvas_id": 0}]
        with pytest.raises(prt_library_job.Invalid):
            prt_library_job.send(cfg, None, job["id"], rec["id"], plate=2)
        with pytest.raises(KeyError):
            prt_library_job.get(cfg, None, "zzzz")
    finally:
        prt_driver.close_all()
        fake.stop()
