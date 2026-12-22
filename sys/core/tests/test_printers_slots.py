# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The multi-material unit's slots read from the printer (owner, 20 Dec: «che Aurora sappia quali bobine sono
caricate leggendole dalla stampante»): the 2005 answer made into slots (prt_lanmqtt_slots), the driver asking it only
as a read and keeping it a while, and prt_spools.sync — the spool already in a slot kept, the closest spool of that
material placed, a new one made with the default grams, an empty slot freed, an unknown material left alone, never a
duplicate. The messages are synthetic; their form is the one documented in docs/local/N180_ricerca.md §9."""
import json

import pytest

from aurora import prt_driver, prt_lanmqtt, prt_lanmqtt_slots as S, prt_net, prt_spools, prt_store
from fake_printer import FakePrinter

CODE = "code-of-the-test-7731"


def tray(tid, kind="PLA", colour="#FFFFFF", status=1, name="PLA", brand="Maker"):
    return {"tray_id": tid, "brand": brand, "filament_type": kind, "filament_name": name, "filament_color": colour,
            "min_nozzle_temp": 190, "max_nozzle_temp": 230, "status": status}


def canvas(*trays, active=3, connected=1):
    return {"active_canvas_id": 0, "active_tray_id": active, "auto_refill": False,
            "canvas_list": [{"canvas_id": 0, "connected": connected, "tray_list": list(trays)}]}


def slot(n, kind="PLA", hexv="#FFFFFF", loaded=True, name="", brand=""):
    return {"slot": n, "loaded": loaded, "material": kind if loaded else "", "hex": hexv if loaded else "",
            "name": name, "brand": brand}


# ---- the answer made into slots -------------------------------------------------------------------------------------
def test_the_answer_becomes_slots():
    got = S.slots_of(canvas(tray(0, colour="#ffffff"), tray(1, colour="6A1B9A", status=2),
                            tray(2, kind="?", colour="", status=0, name="—", brand="—"), tray(3, colour="#000000"),
                            active=1))
    assert [s["slot"] for s in got] == [1, 2, 3, 4]
    assert got[0] == {"slot": 1, "unit": 0, "tray": 0, "loaded": True, "material": "PLA", "hex": "#FFFFFF",
                      "name": "PLA", "brand": "Maker", "active": False}
    assert got[1]["hex"] == "#6A1B9A" and got[1]["loaded"] and got[1]["active"]     # status 2: in use, loaded
    assert got[2]["loaded"] is False and got[2]["material"] == "" and got[2]["brand"] == ""


@pytest.mark.parametrize("info", [None, {}, {"canvas_list": "x"}, canvas(tray(0), connected=0),
                                  {"canvas_list": [{"canvas_id": 9, "connected": 1, "tray_list": [tray(0)]}]},
                                  canvas({"tray_id": "x"}, tray(7))])
def test_no_unit_or_nonsense_gives_none(info):
    assert S.slots_of(info) is None


def test_labels_and_colours_are_bounded():
    got = S.slots_of(canvas(tray(0, kind="<b>PLA</b>", colour="#12345", name="x" * 500)))
    assert got[0]["material"] == "" and got[0]["hex"] == "" and got[0]["name"] == ""


# ---- the driver: a read, kept a while -------------------------------------------------------------------------------
@pytest.fixture
def fake():
    f = FakePrinter(code=CODE).start()
    yield f
    f.stop()


def test_the_state_carries_the_slots_and_asks_them_once(fake):
    fake.canvas = canvas(tray(0), tray(1, colour="#000000"), tray(2, status=0), tray(3))
    d = prt_lanmqtt.LanMqtt("127.0.0.1", "", CODE, dict(fake.ports))
    try:
        st = d.status()
        assert [s["loaded"] for s in st["slots"]] == [True, True, False, True]
        d.status()
        assert fake.methods.count(2005) == 1                              # kept SLOTS_S: one question
        assert d.slots(fresh=True)[1]["hex"] == "#000000" and fake.methods.count(2005) == 2
        assert set(fake.methods) <= {1002, 2005}                          # only reads were sent
    finally:
        d.close()


def test_a_printer_without_the_unit(fake):
    d = prt_lanmqtt.LanMqtt("127.0.0.1", "", CODE, dict(fake.ports))
    try:
        assert d.status()["slots"] is None and d.status()["state"] == "idle"
        assert fake.methods.count(2005) == 1                              # 1001 remembered: not asked again
    finally:
        d.close()


# ---- the spools follow the slots ------------------------------------------------------------------------------------
def _spool(cfg, **kw):
    return prt_spools.save(cfg, None, {"material": "PLA", **kw})


def test_the_spools_already_assigned_stay_and_nothing_is_duplicated(cfg):
    w = _spool(cfg, colour="bianco", hex="#F5F5F5", slot=1, printer="p1")
    v = _spool(cfg, colour="viola", hex="#5B2C83", slot=2, printer="p1")
    g = _spool(cfg, colour="verde", hex="#2E8B7A", slot=3, printer="p1")
    k = _spool(cfg, colour="nero", hex="#111111", slot=4, printer="p1")
    other = _spool(cfg, colour="grigio", hex="#888888")
    slots = [slot(1, hexv="#FFFFFF"), slot(2, hexv="#7B3FA0"), slot(3, hexv="#3CB39A"), slot(4, hexv="#000000")]
    out = prt_spools.sync(cfg, None, "p1", slots)
    assert out["kept"] == [w["id"], v["id"], g["id"], k["id"]] and not out["created"] and not out["freed"]
    mine = {s["id"]: s for s in prt_spools.mine(cfg, None)}
    assert len(mine) == 5 and mine[other["id"]]["slot"] is None
    assert [mine[x["id"]]["slot"] for x in (w, v, g, k)] == [1, 2, 3, 4]


def test_the_closest_spool_of_the_material_is_placed_and_the_old_one_freed(cfg):
    red = _spool(cfg, colour="rosso", hex="#C62828")
    blue = _spool(cfg, colour="blu", hex="#1E3A8A")
    petg = _spool(cfg, material="PETG", colour="blu", hex="#1E3A8A")
    old = _spool(cfg, colour="bianco", hex="#FFFFFF", slot=2, printer="p1")
    out = prt_spools.sync(cfg, None, "p1", [slot(2, hexv="#203C8C")])
    assert out["assigned"] == [blue["id"]] and out["freed"] == [old["id"]]
    mine = {s["id"]: s for s in prt_spools.mine(cfg, None)}
    assert (mine[blue["id"]]["slot"], mine[blue["id"]]["printer"]) == (2, "p1")
    assert mine[old["id"]]["slot"] is None and mine[red["id"]]["slot"] is None and mine[petg["id"]]["slot"] is None


def test_a_spool_not_found_is_made_with_the_default_grams(cfg):
    _spool(cfg, colour="rosso", hex="#C62828")
    out = prt_spools.sync(cfg, None, "p1", [slot(1, kind="PETG", hexv="#00AA00", name="PETG Basic", brand="Maker")])
    new = next(s for s in prt_spools.mine(cfg, None) if s["id"] == out["created"][0])
    assert (new["material"], new["hex"], new["slot"], new["printer"]) == ("PETG", "#00AA00", 1, "p1")
    assert new["initial_g"] == new["remaining_g"] == 1000.0 and new["profile"] == "Maker PETG Basic"
    assert new["notes"] in ("letta dalla stampante", "read from the printer")
    again = prt_spools.sync(cfg, None, "p1", [slot(1, kind="PETG", hexv="#00AA00")])
    assert again["kept"] == [new["id"]] and not again["created"]                 # the second read: no duplicate


def test_an_empty_slot_frees_and_an_unknown_one_is_left(cfg):
    a = _spool(cfg, hex="#FFFFFF", slot=1, printer="p1")
    b = _spool(cfg, hex="#000000", slot=2, printer="p1")
    c = _spool(cfg, hex="#000000", slot=1, printer="p2")                         # another printer's slot 1
    out = prt_spools.sync(cfg, None, "p1", [slot(1, loaded=False), slot(2, kind="")])
    assert out["freed"] == [a["id"]] and out["unknown"] == [2]
    mine = {s["id"]: s for s in prt_spools.mine(cfg, None)}
    assert mine[a["id"]]["slot"] is None and mine[b["id"]]["slot"] == 2 and mine[c["id"]]["slot"] == 1


def test_two_slots_of_the_same_colour_take_two_spools(cfg):
    a = _spool(cfg, hex="#000000")
    b = _spool(cfg, hex="#101010")
    out = prt_spools.sync(cfg, None, "p1", [slot(1, hexv="#000000"), slot(2, hexv="#000000")])
    assert sorted(out["assigned"]) == sorted([a["id"], b["id"]]) and not out["created"]


def test_nothing_changed_nothing_written(cfg):
    _spool(cfg, hex="#FFFFFF", slot=1, printer="p1")
    f = prt_spools._file(cfg, None)
    before = f.stat().st_mtime_ns
    prt_spools.sync(cfg, None, "p1", [slot(1, hexv="#FAFAFA")])
    assert f.stat().st_mtime_ns == before


def test_delta_e():
    assert prt_spools.delta_e("#FFFFFF", "#FFFFFF") == 0
    assert prt_spools.delta_e("#FFFFFF", "#000000") == pytest.approx(100, abs=0.1)
    assert prt_spools.delta_e("", "#000000") is None


# ---- through the state read, and the button's read ------------------------------------------------------------------
def test_the_state_read_syncs_the_spools(cfg, monkeypatch):
    from aurora import prt_actions                              # its logger wants the test's configuration
    fake = FakePrinter(code=CODE, tick=10.0).start()
    fake.canvas = canvas(tray(0), tray(1, colour="#000000"), tray(2, status=0), tray(3, kind="?", status=1))
    monkeypatch.setattr(prt_net, "LOOPBACK_FOR_TESTS", True)
    monkeypatch.setitem(prt_driver.PORTS, "lan_mqtt", dict(fake.ports))
    prt_actions._synced.clear()
    try:
        rec = prt_store.save(cfg, None, {"name": "Officina", "driver": "lan_mqtt", "address": "127.0.0.1", "code": CODE})
        white = _spool(cfg, hex="#FAFAFA", slot=1, printer=rec["id"])
        gone = _spool(cfg, hex="#2E8B7A", slot=3, printer=rec["id"])
        st = prt_actions.status(cfg, None, rec["id"])
        assert len(st["slots"]) == 4
        mine = {s["id"]: s for s in prt_spools.mine(cfg, None)}
        assert mine[white["id"]]["slot"] == 1 and mine[gone["id"]]["slot"] is None
        black = [s for s in mine.values() if s["hex"] == "#000000"]
        assert len(black) == 1 and black[0]["slot"] == 2 and len(mine) == 3
        out = prt_actions.read_slots(cfg, None, rec["id"])
        assert out["spools"]["unknown"] == [4] and not out["spools"]["created"]
        assert len(prt_spools.mine(cfg, None)) == 3
        assert set(fake.methods) <= {1002, 1036, 2005}                     # only reads (1036: the history)
        print(json.dumps({"slots": len(out["slots"])}))
    finally:
        prt_driver.close_all()
        fake.stop()
