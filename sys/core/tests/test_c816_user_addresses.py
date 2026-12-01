# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C816: a user's address that did not resolve was accepted when saved, and the API's own call to it (the camera's
picture) resolved the name again later: a name that leads to a public address at saving and to the house a moment
after (DNS rebinding) reached the LAN. Invented names and addresses; nothing is resolved for real."""
import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "aurora" / "api" / "home.py"


class _Admin(dict):
    def __getitem__(self, k):
        return self.get(k, "")


@pytest.fixture
def core_guard(cfg, monkeypatch):
    from aurora import sys_config
    monkeypatch.setattr(sys_config, "get", lambda: cfg)       # the test's installation, never this machine's
    from aurora.api import core, core_guard as g  # noqa: F401 — core first (its guard imports from it)
    return g


def _fail(host):
    raise OSError("no such name")


def test_a_name_that_does_not_resolve_is_refused_for_a_user(core_guard, monkeypatch):
    monkeypatch.setattr(core_guard, "_admin", lambda: "boss")
    why = core_guard.address_problem("AURORA_HA_URL", "http://later.example:8123", "carla", _Admin(), resolve=_fail)
    assert why and "does not resolve" in why
    ok = core_guard.address_problem("AURORA_HA_URL", "http://ha.example:8123", "carla", _Admin(),
                                    resolve=lambda h: ["93.184.215.14"])   # a public address (TEST-NET is not «global»)
    assert ok is None                                    # public: allowed, as before
    assert core_guard.address_problem("AURORA_HA_URL", "http://later.example", "boss", _Admin(), resolve=_fail) is None


def test_the_house_names_and_literal_addresses_keep_their_rules(core_guard, monkeypatch):
    monkeypatch.setattr(core_guard, "_admin", lambda: "boss")
    assert "admin's to set" in core_guard.address_problem("AURORA_HA_URL", "http://ha.local:8123", "carla", _Admin(),
                                                          resolve=_fail)
    admin = _Admin(AURORA_HA_URL="http://192.168.50.9:8123")
    assert core_guard.address_problem("AURORA_HA_URL", "http://192.168.50.9:8123", "carla", admin) is None


def test_the_camera_of_a_user_goes_to_the_address_checked_then():
    src = SRC.read_text(encoding="utf-8")
    fn = next(n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.AsyncFunctionDef) and n.name == "home_camera")
    body = ast.get_source_segment(src, fn)
    user_part, admin_part = body.split("    else:\n", 1)
    assert "net_public.request(" in user_part and "_same_as_admin(url, admin_view)" in user_part
    assert "httpx.AsyncClient" not in user_part and "httpx.AsyncClient" in admin_part
