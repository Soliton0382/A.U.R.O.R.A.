# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C898 (N176 L5, the owner's default of 4 Dec): a user who is not the admin keeps a printer only on an address the
admin approved (this machine's list), checked at save and at every call; the admin on any private address but this
server, the gateway, the firewall and the protected ones — a record he saved before keeps working. Made-up users and
addresses; no printer is reached (the driver's session is a stand-in)."""
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
REC = {"name": "P1", "driver": "", "address": "192.168.1.50"}


@pytest.fixture
def house(cfg, monkeypatch):
    global prt_actions, prt_driver, prt_store           # imported once the test's configuration is in place
    from aurora import prt_actions, prt_driver, prt_store, sec_fwapi
    from aurora import sys_users_layout as L
    from aurora.sys_users import Users
    (cfg.path("AURORA_STATUS_DIR")).mkdir(parents=True, exist_ok=True)
    (cfg.path("AURORA_STATUS_DIR") / "users_layout.json").write_text(json.dumps({"layout": 1, "admin": "boss"}))
    users = Users(cfg)
    for n, role in (("boss", "admin"), ("anna", "user")):
        users.add(n, role, f"the long password of {n}")
        L.make_home(cfg, n)
    monkeypatch.setattr(sec_fwapi, "_own_addresses", lambda: {"127.0.0.1", "192.168.1.10"})
    monkeypatch.setattr(prt_driver, "session", lambda user, rec, ip, code: "driver")
    cfg.values.update(AURORA_DEFENCE_PROTECTED="192.168.1.200/32")
    REC["driver"] = next(iter(prt_driver.drivers()))
    return cfg


def _approve(cfg, *addresses):
    f = cfg.path("AURORA_STATUS_DIR") / "printers" / "allowed.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"addresses": list(addresses)}))


def test_a_user_s_unapproved_address_is_refused_at_save_and_at_call(house):
    with pytest.raises(prt_store.Invalid):
        prt_store.save(house, "anna", dict(REC))
    _approve(house, "192.168.1.50")
    pid = prt_store.save(house, "anna", dict(REC))["id"]
    _approve(house)                                      # the admin takes it back: the next call refused
    with pytest.raises(ValueError):
        prt_actions._driver(house, "anna", pid)


def test_a_user_s_approved_address_works(house):
    _approve(house, "192.168.1.50")
    pid = prt_store.save(house, "anna", dict(REC))["id"]
    assert prt_actions._driver(house, "anna", pid)[1] == "driver"


@pytest.mark.parametrize("addr", ["192.168.1.10", "192.168.1.200"])
def test_the_admin_never_saves_this_server_or_a_protected_address(house, addr):
    with pytest.raises(prt_store.Invalid):
        prt_store.save(house, "boss", {**REC, "address": addr})


def test_the_admin_never_saves_the_gateway(house, monkeypatch):
    monkeypatch.setattr("aurora.prt_policy._gateways", lambda: {"192.168.1.1"})
    with pytest.raises(prt_store.Invalid):
        prt_store.save(house, "boss", {**REC, "address": "192.168.1.1"})


def test_the_admin_s_existing_record_keeps_working(house):
    pid = prt_store.save(house, "boss", dict(REC))["id"]
    house.values.update(AURORA_DEFENCE_PROTECTED="192.168.1.50/32")    # protected after it was saved
    assert prt_actions._driver(house, "boss", pid)[1] == "driver"


def test_the_list_is_the_admin_s_route():
    src = (ROOT / "aurora" / "api" / "printers.py").read_text()
    assert '@router.put("/v1/aurora/printers/allowed", dependencies=[Depends(admin_only)])' in src
    assert src.index("/v1/aurora/printers/allowed") < src.index('@router.put("/v1/aurora/printers/{pid}"')
