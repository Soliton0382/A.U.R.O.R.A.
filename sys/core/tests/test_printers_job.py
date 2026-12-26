# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N180 phase B, a print job from a project's model (prt_job) with the stand-in slicer and the fake printer on
127.0.0.1: two parts on two spools become two filament slots and the unit's slot map from where the spools are loaded;
the infill follows each part's role; the zip for a USB stick holds the G-code and the sheet; sending uploads the file
and asks the print through an approval card (never started before it), with the parts, spools, time and grams."""
import hashlib
import io
import json
import time
import zipfile

import pytest

from aurora import prt_driver, prt_job, prt_net, prt_spools, prt_store
from aurora.sys_approvals import Approvals
from fake_printer import FakePrinter
from test_printers_slice import STD, calls, use_fake
from test_prj_print import _box

CODE = "code-of-the-test-5521"


@pytest.fixture
def project(cfg):
    m = cfg.path("AURORA_PROJECTS_DIR") / "braccio" / "cad" / "v1"
    m.mkdir(parents=True)
    (m / "parts.json").write_text(json.dumps({"parts": [
        {"sign": 10, "name": "Base", "size_mm": [40.0, 40.0, 8.0]},
        {"sign": 20, "name": "Leva", "size_mm": [60.0, 10.0, 10.0]}]}), encoding="utf-8")
    (m / "part_0.stl").write_text(_box("a", 40, 40, 8), encoding="utf-8")
    (m / "part_1.stl").write_text(_box("b", 60, 10, 10), encoding="utf-8")
    return "braccio"


def spools(cfg, pid=""):
    a = prt_spools.save(cfg, None, {"material": "PLA", "colour": "viola", "profile": "Test PLA", "remaining_g": 800,
                                    "slot": 1, "printer": pid})
    b = prt_spools.save(cfg, None, {"material": "PLA", "colour": "nero", "remaining_g": 3, "slot": 3, "printer": pid})
    return a, b


def body(a, b, **more):
    return {"nozzle": "0.4", "process": STD, "parts": [{"sign": 10, "spool": a["id"], "role": "estetica"},
                                                       {"sign": 20, "spool": b["id"], "role": "strutturale"}], **more}


def test_two_parts_two_spools_two_slots_and_the_roles(cfg, tmp_path, project):
    rec = use_fake(cfg, tmp_path)
    a, b = spools(cfg, "p1")
    job = prt_job.make(cfg, None, project, "v1", body(a, b))
    assert [(f["t"], f["spool"]["id"], f["preset"]) for f in job["filaments"]] == [(0, a["id"], "Test PLA"),
                                                                                  (1, b["id"], "Test PLA")]
    assert any("no profile of its own" in w for w in job["warnings"])       # b has none: its material's preset
    assert any("3 g left" in w for w in job["warnings"])                    # b has too little left
    ms = calls(rec)[-1]["model_settings"]
    lever = ms[ms.index('value="part_1.stl"'):]
    assert 'key="sparse_infill_density" value="40%"' in lever and 'key="wall_loops" value="5"' in lever
    assert "sparse_infill" not in ms[:ms.index('value="part_1.stl"')]         # estetica: the process as it is
    assert [p["weight_g"] for p in job["parts"]] == [2.75, 4.0]
    job_rec = {**job}
    assert prt_job.slot_map(cfg, None, job_rec, "p1", "Officina") == [{"t": 0, "tray_id": 0, "canvas_id": 0},
                                                                      {"t": 1, "tray_id": 2, "canvas_id": 0}]
    with pytest.raises(prt_job.Invalid, match="load"):
        prt_job.slot_map(cfg, None, job_rec, "another", "Altra")
    print(json.dumps({"slot_map": "t0→tray0, t1→tray2"}))


def test_what_is_refused(cfg, tmp_path, project):
    use_fake(cfg, tmp_path)
    a, b = spools(cfg)
    for bad, why in ((body(a, {"id": "deadbeef"}), "not yours"),
                     ({**body(a, b), "parts": [{"sign": 99, "spool": a["id"]}]}, "not a printable part"),
                     ({**body(a, b), "parts": [{"sign": 10, "spool": a["id"], "role": "magica"}]}, "role"),
                     ({**body(a, b), "nozzle": "0.6"}, "no presets"),
                     ({**body(a, b), "parts": []}, "parts"),
                     (body(a, b, change={"z": 4, "spool": b["id"]}), "one filament")):
        with pytest.raises(ValueError, match=why):
            prt_job.make(cfg, None, project, "v1", bad)
    with pytest.raises(ValueError):
        prt_job.make(cfg, None, "../fuori", "v1", body(a, b))


def test_a_colour_change_and_the_usb_stick(cfg, tmp_path, project):
    use_fake(cfg, tmp_path)
    a, b = spools(cfg)
    job = prt_job.make(cfg, None, project, "v1", {"nozzle": "0.4", "process": STD,
                                                  "parts": [{"sign": 10, "spool": a["id"]}],
                                                  "change": {"z": 4, "spool": b["id"]}})
    assert job["change"] == {"z": 4.0, "t": 1, "spool": b["id"]} and len(job["filaments"]) == 2
    data, name = prt_job.usb_zip(cfg, None, project, job["id"], "it")
    z = zipfile.ZipFile(io.BytesIO(data))
    assert name == f"braccio-v1-{job['id']}.zip" and sorted(z.namelist()) == ["LEGGIMI.txt", job["file"]]
    sheet = z.read("LEGGIMI.txt").decode()
    for words in ("Ugello: 0.4 mm", f"Processo: {STD}", "T0: PLA viola", "T1: PLA nero", "Cambio colore a 4.0 mm",
                  "Tempo stimato dallo slicer", "ruolo estetica", "riempimento del processo"):
        assert words in sheet, words
    en = zipfile.ZipFile(io.BytesIO(prt_job.usb_zip(cfg, None, project, job["id"], "en")[0]))
    assert "Nozzle: 0.4 mm" in en.read("README.txt").decode()
    with pytest.raises(KeyError):
        prt_job.usb_zip(cfg, None, project, "../../x", "it")


def test_old_jobs_go(cfg, tmp_path, project):
    use_fake(cfg, tmp_path)
    a, _ = spools(cfg)
    ids = [prt_job.make(cfg, None, project, "v1", {"nozzle": "0.4", "process": STD,
                                                   "parts": [{"sign": 10, "spool": a["id"]}]})["id"]
           for _ in range(prt_job.KEEP + 2)]
    kept = sorted(p.name for p in prt_job._jobs(cfg, None, project).iterdir())
    assert len(kept) == prt_job.KEEP and ids[-1] in kept


def test_send_uploads_then_waits_for_the_approval(cfg, tmp_path, project, monkeypatch):
    from aurora import prt_actions                              # its logger wants the test's configuration
    use_fake(cfg, tmp_path)
    fake = FakePrinter(code=CODE, tick=10.0).start()
    monkeypatch.setattr(prt_net, "LOOPBACK_FOR_TESTS", True)
    monkeypatch.setitem(prt_driver.PORTS, "lan_mqtt", dict(fake.ports))
    try:
        rec = prt_store.save(cfg, None, {"name": "Officina", "driver": "lan_mqtt", "address": "127.0.0.1", "code": CODE})
        a, b = spools(cfg, rec["id"])
        job = prt_job.make(cfg, None, project, "v1", body(a, b))
        t0 = time.monotonic()
        out = prt_job.send(cfg, None, project, job["id"], rec["id"])
        sent_s = round(time.monotonic() - t0, 3)
        gcode = (prt_job._jobs(cfg, None, project) / job["id"] / job["gcode"]).read_bytes()
        assert hashlib.md5(fake.stored[job["file"]]).hexdigest() == hashlib.md5(gcode).hexdigest()
        assert out["uploaded"]["md5"] == hashlib.md5(gcode).hexdigest()
        time.sleep(0.3)
        assert fake.methods.count(1020) == 0                                # nothing started before the approval
        item = Approvals(cfg).get(out["approval"])
        card = item["preview"]["job"]
        assert item["kind"] == "printer_start" and item["status"] == "pending"
        assert [p["name"] for p in card["parts"]] == ["Base", "Leva"] and card["parts"][1]["spool"] == "PLA nero"
        assert card["time_s"] == job["stats"]["time_s"] and card["weight_g"] == job["stats"]["weight_g"]
        assert [f["spool"] for f in card["filaments"]] == ["PLA viola", "PLA nero"]
        assert item["action"]["size"] == len(gcode)                         # C1098: bound to the file as it was
        swapped = prt_actions.approved_start(cfg, None, {**item["action"], "size": len(gcode) + 1})
        assert not swapped["ok"] and "changed" in swapped["error"] and fake.methods.count(1020) == 0
        done = prt_actions.approved_start(cfg, None, item["action"])          # what the Approvals' executor runs
        assert done["ok"] and fake.methods.count(1020) == 1
        assert fake.last_start["config"]["slot_map"] == [{"t": 0, "canvas_id": 0, "tray_id": 0},
                                                         {"t": 1, "canvas_id": 0, "tray_id": 2}]
        print(json.dumps({"send_s": sent_s}))
    finally:
        prt_driver.close_all()
        fake.stop()


def test_a_busy_printer_gets_the_whole_file_again(cfg, tmp_path, project, monkeypatch):
    from aurora import prt_actions                              # its logger wants the test's configuration
    use_fake(cfg, tmp_path)
    fake = FakePrinter(code=CODE, tick=10.0).start()
    monkeypatch.setattr(prt_net, "LOOPBACK_FOR_TESTS", True)
    monkeypatch.setitem(prt_driver.PORTS, "lan_mqtt", dict(fake.ports))
    try:
        rec = prt_store.save(cfg, None, {"name": "Officina", "driver": "lan_mqtt", "address": "127.0.0.1", "code": CODE})
        a, b = spools(cfg, rec["id"])
        job = prt_job.make(cfg, None, project, "v1", body(a, b))
        fake.busy_upload, fake.busy_at, fake.puts = True, 1, 0
        out = prt_actions.upload(cfg, None, rec["id"], prt_job._jobs(cfg, None, project) / job["id"] / job["gcode"],
                                 job["file"])
        assert out["pieces"] == 1 and fake.puts == 2 and job["file"] in fake.stored
    finally:
        prt_driver.close_all()
        fake.stop()
