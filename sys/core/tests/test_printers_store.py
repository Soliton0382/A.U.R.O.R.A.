# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N180 phase A: each user's printers and spools on disk (prt_store, prt_spools) — sealed, the code never shown, one
user's records never another's, the admin's list without codes (spools: only counts)."""
import json

import pytest

from aurora import prt_spools, prt_store
from conftest import private


def _add(cfg, user, **kw):
    body = {"name": "Officina", "driver": "lan_mqtt", "address": "192.168.1.50", "code": "s3cr3t-code", **kw}
    return prt_store.save(cfg, user, body)


def test_saved_sealed_and_the_code_never_public(cfg):
    rec = _add(cfg, None)
    f = prt_store._file(cfg, None)
    raw = f.read_bytes()
    assert raw.startswith(b"AURSEAL1") and b"s3cr3t-code" not in raw and private(f)
    pub = prt_store.mine(cfg, None)
    assert pub[0]["code"] == "set" and "s3cr3t-code" not in json.dumps(pub)
    assert prt_store.get(cfg, None, rec["id"])["code"] == "s3cr3t-code"


def test_light_auto_is_kept_and_public(cfg):
    """Owner, 20 Dec: the light on only while it prints — a choice per printer, off unless asked."""
    rec = _add(cfg, None)
    assert prt_store.mine(cfg, None)[0]["light_auto"] is False
    prt_store.save(cfg, None, {"light_auto": True}, rec["id"])
    assert prt_store.get(cfg, None, rec["id"])["light_auto"] is True and prt_store.mine(cfg, None)[0]["light_auto"]
    assert prt_store.get(cfg, None, rec["id"])["code"] == "s3cr3t-code"           # the code kept


def test_default_and_empty_codes_are_flagged(cfg):
    a = _add(cfg, None, name="A", code="123456")
    b = _add(cfg, None, name="B", code="")
    states = {p["name"]: p["code"] for p in prt_store.mine(cfg, None)}
    assert states == {"A": "default", "B": "empty"}
    prt_store.save(cfg, None, {"code": ""}, a["id"])              # an empty field keeps the code
    assert prt_store.get(cfg, None, a["id"])["code"] == "123456"
    prt_store.save(cfg, None, {"clear_code": True}, a["id"])
    assert prt_store.get(cfg, None, a["id"])["code"] == "" and b["id"] != a["id"]


@pytest.mark.parametrize("body", [{"name": ""}, {"driver": "nope"}, {"address": "8.8.8.8"}, {"address": "127.0.0.1"},
                                  {"serial": "a b"}, {"code": "x" * 65}])
def test_invalid_records_are_refused(cfg, body):
    with pytest.raises(prt_store.Invalid):
        _add(cfg, None, **body)
    assert prt_store.mine(cfg, None) == []


def test_users_do_not_see_each_other(cfg):
    import json as _j
    (cfg.path("AURORA_STATUS_DIR")).mkdir(parents=True, exist_ok=True)
    (cfg.path("AURORA_STATUS_DIR") / "users_layout.json").write_text(_j.dumps({"layout": 1, "admin": "boss"}))
    (cfg.path("AURORA_STATUS_DIR") / "printers").mkdir(exist_ok=True)       # C898: the admin approved the address
    (cfg.path("AURORA_STATUS_DIR") / "printers" / "allowed.json").write_text(_j.dumps({"addresses": ["192.168.1.50"]}))
    a = _add(cfg, "boss")
    _add(cfg, "guest", name="Guest's")
    assert [p["name"] for p in prt_store.mine(cfg, "guest")] == ["Guest's"]
    assert prt_store.get(cfg, "guest", a["id"]) is None and not prt_store.delete(cfg, "guest", a["id"])
    with pytest.raises(KeyError):
        prt_store.save(cfg, "guest", {"name": "x"}, a["id"])
    assert prt_store._file(cfg, "boss") != prt_store._file(cfg, "guest")
    rows = prt_store.everyone(cfg, ["boss", "guest"])
    assert {r["user"] for r in rows} == {"boss", "guest"} and "s3cr3t-code" not in json.dumps(rows)
    assert all("code" not in r for r in rows)


def test_a_new_address_forgets_the_last_check(cfg):
    rec = _add(cfg, None)
    prt_store.set_reach(cfg, None, rec["id"], {"ok": True}, "SN42")
    got = prt_store.get(cfg, None, rec["id"])
    assert got["reach"] == {"ok": True} and got["serial"] == "SN42"
    prt_store.save(cfg, None, {"address": "10.0.0.7"}, rec["id"])
    assert prt_store.get(cfg, None, rec["id"])["reach"] is None


def _spool(cfg, user=None, **kw):
    body = {"material": "PLA", "profile": "Generic PLA @nozzle", "colour": "Galaxy black", "hex": "1a1a2e",
            "initial_g": 1000, "remaining_g": 640, "rfid": True, "slot": 2, "printer": "p1", **kw}
    return prt_spools.save(cfg, user, body)


def test_spools_crud_and_checks(cfg):
    s = _spool(cfg)
    assert s["hex"] == "#1A1A2E" and s["diameter"] == 1.75 and s["slot"] == 2 and s["rfid"] is True
    with pytest.raises(prt_spools.Invalid, match="slot 2"):
        _spool(cfg, colour="white")                              # one spool per slot of a printer
    t = _spool(cfg, colour="white", slot=None)
    prt_spools.save(cfg, None, {"remaining_g": 100}, t["id"])
    assert {x["remaining_g"] for x in prt_spools.mine(cfg, None)} == {640, 100}
    for bad in ({"material": ""}, {"hex": "red"}, {"diameter": 3}, {"slot": 5}, {"remaining_g": 2000},
                {"initial_g": -1}):
        with pytest.raises(prt_spools.Invalid):
            _spool(cfg, **{"slot": None, **bad})
    assert prt_spools.delete(cfg, None, t["id"]) and len(prt_spools.mine(cfg, None)) == 1
    assert prt_spools._file(cfg, None).read_bytes().startswith(b"AURSEAL1")


def test_spools_per_user_counts_and_the_phase_b_hook(cfg):
    (cfg.path("AURORA_STATUS_DIR")).mkdir(parents=True, exist_ok=True)
    (cfg.path("AURORA_STATUS_DIR") / "users_layout.json").write_text(json.dumps({"layout": 1, "admin": "boss"}))
    b = _spool(cfg, "boss")
    g = _spool(cfg, "guest")
    assert prt_spools.counts(cfg, ["boss", "guest"]) == {"boss": 1, "guest": 1}
    assert prt_spools.resolve(cfg, "boss", {"part-1": b["id"]})["part-1"]["colour"] == "Galaxy black"
    with pytest.raises(prt_spools.Invalid):
        prt_spools.resolve(cfg, "boss", {"layers 1-20": g["id"]})
    assert not prt_spools.delete(cfg, "guest", b["id"])
