# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C818 (audit 1 Dec): the call's WebSocket goes through the same checks as HTTP's auth — the lockout, the admin
inside a user's account, the features the admin keeps from a person."""
import pytest
from fastapi import HTTPException

from aurora import sys_assist, sys_users_groups
from aurora.sys_devices import COOKIE


@pytest.fixture(autouse=True)
def outside():
    """_who called here outside a request: the assistance it notes (C1142) never left for the next test."""
    tok = sys_assist.INSIDE.set(None)
    yield
    sys_assist.INSIDE.reset(tok)


class WS:
    def __init__(self, bearer="", cookie="", path="/v1/aurora/call/c1/audio"):
        self.headers = {"authorization": f"Bearer {bearer}"} if bearer else {}
        self.cookies = {COOKIE: cookie} if cookie else {}
        self.url = type("U", (), {"path": path})()
        self.client = type("A", (), {"host": "192.0.2.7"})()


DEVS = {"tok-anna": {"id": "d1", "user": "anna"}, "tok-bruno": {"id": "d2", "user": "bruno"}}


@pytest.fixture
def C(cfg, monkeypatch):
    import importlib
    import sys
    from aurora import sys_config
    monkeypatch.setattr(sys_config, "_cached", cfg)
    for m in [m for m in sys.modules if m.startswith("aurora.api")]:
        monkeypatch.delitem(sys.modules, m)
    for name in ("oai", "runs"):
        importlib.import_module(f"aurora.api.{name}")
    return importlib.import_module("aurora.api.call")


@pytest.fixture
def seen(C, monkeypatch):
    out = {"failed": 0, "locked": False, "steps": [], "assist": None, "kept": set()}
    monkeypatch.setattr(C, "_is_key", lambda b: False)
    monkeypatch.setattr(C, "is_maintenance_key", lambda b: False)
    monkeypatch.setattr(C, "_admin", lambda: "anna")
    monkeypatch.setattr(C.devices, "check", lambda t: DEVS.get(t))

    def locked(ws):
        if out["locked"]:
            raise HTTPException(status_code=429)
    monkeypatch.setattr(C, "_locked", locked)
    monkeypatch.setattr(C, "_failed", lambda ws: out.__setitem__("failed", out["failed"] + 1))
    monkeypatch.setattr(sys_assist, "acting", lambda base, dev: out["assist"] if dev == "d1" else None)
    monkeypatch.setattr(sys_assist, "step", lambda ucfg, by, what, path: out["steps"].append((by, what, path)))
    monkeypatch.setattr("aurora.sys_user_config.for_user", lambda base, u: u)
    monkeypatch.setattr(sys_users_groups, "of_path", lambda p: "voice" if p.startswith("/v1/aurora/call") else None)
    monkeypatch.setattr(sys_users_groups, "may_use", lambda base, u, f, admin: (u, f) not in out["kept"])
    return out


def test_a_device_is_its_user(C, seen):
    assert C._who(WS("tok-bruno")) == "bruno" and C._who(WS(cookie="tok-anna")) == "anna"
    assert seen["failed"] == 0


def test_a_wrong_token_is_counted_and_a_locked_address_refused(C, seen):
    assert C._who(WS("guess")) is False and seen["failed"] == 1
    assert C._who(WS()) is False and seen["failed"] == 1            # no credential at all: a page asking, not a guess
    seen["locked"] = True
    assert C._who(WS("guess")) is False and seen["failed"] == 1     # refused by the lockout first
    assert C._who(WS("tok-bruno")) == "bruno"                       # C427: a valid one still passes


def test_the_re_check_during_the_call_is_no_guess(C, seen):
    assert C._who(WS("revoked"), False) is False and seen["failed"] == 0


def test_the_admin_inside_a_user_s_account_is_that_user_and_logged(C, seen):
    seen["assist"] = {"user": "bruno", "until": 9e9}
    assert C._who(WS("tok-anna")) == "bruno"
    assert seen["steps"] == [("anna", "CALL", "/v1/aurora/call/c1/audio")]


def test_a_feature_kept_from_a_person_is_refused_on_the_socket_too(C, seen):
    seen["kept"].add(("bruno", "voice"))
    assert C._who(WS("tok-bruno")) is False
    assert C._who(WS("tok-anna")) == "anna"                         # the admin's own: never kept
