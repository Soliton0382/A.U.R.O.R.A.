# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The grams of each print taken off its spools (owner, 20 Dec: «che aggiornasse da sola il peso dei fili rimasti»):
prt_usage matches the printer's history to Aurora's jobs by file name, takes a finished print whole and a stopped one
in proportion (layers seen, else time run), once; a print not made by Aurora is listed «not counted», nothing
invented; the spool says what set its grams last. Synthetic histories and jobs only."""
import json
import time

from aurora import prt_driver, prt_library, prt_net, prt_spools, prt_store, prt_usage
from fake_printer import FakePrinter

CODE = "code-of-the-test-8812"


def library_job(cfg, spools, file="gatto-1a2b3c4d.gcode", grams=(10.0, 4.0), layers=100, time_s=3600):
    d = prt_library.folder(cfg, None) / prt_library.JOBS / "1a2b3c4d"
    d.mkdir(parents=True, exist_ok=True)
    job = {"id": "1a2b3c4d", "filaments": [{"t": k, "spool": {"id": s["id"], "material": s["material"],
                                                                  "colour": s.get("colour", "")}, "weight_g": g}
                                           for k, (s, g) in enumerate(zip(spools, grams))],
           "plates": [{"n": 1, "file": file, "stats": {"layers": layers, "time_s": time_s, "weight_g": sum(grams),
                                                       "filaments": [{"id": k + 1, "weight_g": g}
                                                                     for k, g in enumerate(grams)]}}]}
    (d / "job.json").write_text(json.dumps(job), encoding="utf-8")


def hist(task, name, result=1, begin=1000, end=4600):
    return {"task": task, "name": name, "result": result, "begin": begin, "end": end}


def two(cfg):
    a = prt_spools.save(cfg, None, {"material": "PLA", "colour": "bianco", "remaining_g": 500, "initial_g": 1000})
    b = prt_spools.save(cfg, None, {"material": "PLA", "colour": "nero", "remaining_g": 2, "initial_g": 1000})
    return a, b


def left(cfg):
    return {s["id"]: s for s in prt_spools.mine(cfg, None)}


def test_a_finished_print_is_taken_off_once(cfg):
    a, b = two(cfg)
    library_job(cfg, [a, b])
    out = prt_usage.account(cfg, None, "p1", [hist("t1", "gatto-1a2b3c4d.gcode")])
    assert [x["how"] for x in out["counted"]] == ["done"] and out["counted"][0]["spools"] == {a["id"]: 10.0,
                                                                                             b["id"]: 4.0}
    got = left(cfg)
    assert got[a["id"]]["remaining_g"] == 490.0 and got[b["id"]]["remaining_g"] == 0.0     # never below 0
    assert got[a["id"]]["updated"]["kind"] == "print" and got[a["id"]]["updated"]["name"] == "gatto-1a2b3c4d.gcode"
    again = prt_usage.account(cfg, None, "p1", [hist("t1", "gatto-1a2b3c4d.gcode")])
    assert again == {"counted": [], "not_counted": []} and left(cfg)[a["id"]]["remaining_g"] == 490.0


def test_a_stopped_print_by_the_layers_seen_else_by_the_time(cfg):
    a, b = two(cfg)
    library_job(cfg, [a, b])
    prt_usage._now.clear()
    prt_usage.seen(cfg, None, "p1", {"state": "printing", "file": "gatto-1a2b3c4d.gcode", "layer": 25, "layers": 100})
    out = prt_usage.account(cfg, None, "p1", [hist("t2", "gatto-1a2b3c4d", result=2)])
    assert out["counted"][0]["how"] == "layers" and out["counted"][0]["spools"][a["id"]] == 2.5
    prt_usage._now.clear()
    out = prt_usage.account(cfg, None, "p1", [hist("t3", "gatto-1a2b3c4d.gcode", result=3, begin=0, end=1800)])
    assert out["counted"][0]["how"] == "time" and out["counted"][0]["fraction"] == 0.5
    out = prt_usage.account(cfg, None, "p1", [hist("t4", "gatto-1a2b3c4d.gcode", result=2, begin=None, end=None)])
    assert out["not_counted"][0]["why"] == "no_progress"


def test_prints_not_made_by_aurora_are_listed_not_counted(cfg):
    a, _ = two(cfg)
    out = prt_usage.account(cfg, None, "p1", [hist("t5", "from-the-display.gcode"), hist("t6", "x", result=0)])
    assert [x["why"] for x in out["not_counted"]] == ["not_aurora"] and not out["counted"]   # result 0: not ended
    assert left(cfg)[a["id"]]["remaining_g"] == 500.0
    assert [x["key"] for x in prt_usage.ledger(cfg, None)] == ["p1:t5"]


def test_a_project_job_counts_too(cfg):
    a, _ = two(cfg)
    d = prt_usage.L.place(cfg.base or cfg, "state", None) / "print_jobs" / "braccio" / "j1"
    d.mkdir(parents=True)
    (d / "job.json").write_text(json.dumps({"file": "braccio-v1-j1.gcode", "stats": {"layers": 10, "time_s": 60},
                                            "filaments": [{"t": 0, "spool": {"id": a["id"], "material": "PLA"},
                                                           "weight_g": 7.25}]}), encoding="utf-8")
    assert prt_usage.now_using(cfg, None, "braccio-v1-j1.gcode") == [{"spool": a["id"], "label": "PLA", "grams": 7.2}]
    prt_usage.account(cfg, None, "p1", [hist("t7", "braccio-v1-j1.gcode")])
    assert left(cfg)[a["id"]]["remaining_g"] == 492.8


def test_who_set_the_grams(cfg):
    a, _ = two(cfg)
    assert a["updated"] is None
    same = prt_spools.save(cfg, None, {"remaining_g": 500, "colour": "bianco latte"}, a["id"])
    assert same["updated"] is None                                       # the grams unchanged: nothing said
    by_hand = prt_spools.save(cfg, None, {"remaining_g": 420}, a["id"])
    assert by_hand["updated"]["kind"] == "hand"
    new = prt_spools.sync(cfg, None, "p1", [{"slot": 1, "loaded": True, "material": "PETG", "hex": "#00AA00"}])
    assert left(cfg)[new["created"][0]]["updated"]["kind"] == "printer"


def test_the_state_read_accounts_a_print_that_just_ended(cfg, monkeypatch):
    from aurora import prt_actions                              # its logger wants the test's configuration
    fake = FakePrinter(code=CODE, tick=10.0).start()
    monkeypatch.setattr(prt_net, "LOOPBACK_FOR_TESTS", True)
    monkeypatch.setitem(prt_driver.PORTS, "lan_mqtt", dict(fake.ports))
    prt_usage._now.clear()
    prt_usage._last.clear()
    try:
        rec = prt_store.save(cfg, None, {"name": "Officina", "driver": "lan_mqtt", "address": "127.0.0.1", "code": CODE})
        a, b = two(cfg)
        library_job(cfg, [a, b], file="benchy.gcode")
        fake.history = [{"task_id": "h1", "task_name": "benchy.gcode", "begin_time": 1, "end_time": 3601,
                         "task_status": 1, "time_lapse_video_status": 0, "time_lapse_video_url": ""}]
        with fake.lock:
            fake._set(machine_status={"status": 2, "sub_status": 2075, "progress": 40},
                      print_status={"filename": "benchy.gcode", "current_layer": 40, "total_layer": 100})
        time.sleep(0.2)
        assert prt_actions.status(cfg, None, rec["id"])["state"] == "printing"
        with fake.lock:
            fake._set(machine_status={"status": 1, "sub_status": 0, "progress": 0}, print_status={"filename": ""})
        end = time.time() + 5
        while time.time() < end and prt_actions.status(cfg, None, rec["id"])["state"] != "idle":
            time.sleep(0.05)
        while time.time() < end and not prt_usage.ledger(cfg, None):
            time.sleep(0.05)
        assert [x["key"] for x in prt_usage.ledger(cfg, None)] == [f"{rec['id']}:h1"]
        assert left(cfg)[a["id"]]["remaining_g"] == 490.0
        out = prt_actions.read_slots(cfg, None, rec["id"])           # the button: nothing counted twice
        assert out["usage"] == {"counted": [], "not_counted": []}
        assert set(fake.methods) <= {1002, 1036, 2005}                   # only reads were sent
    finally:
        prt_driver.close_all()
        fake.stop()
