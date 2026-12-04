# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C892 (N176 L13): an owner's MCP server's «sandbox.read» never names a place inside a person's home (/home, /root) —
only the service's own HOME was refused. Temporary folders stand for the homes."""
import pytest

from aurora import plg_sandbox


def test_another_person_s_home_is_refused(cfg, tmp_path_factory, monkeypatch):
    homes = tmp_path_factory.mktemp("homes")
    place = homes / "someone" / "server"
    place.mkdir(parents=True)
    monkeypatch.setattr(plg_sandbox, "_homes", lambda: [homes])
    with pytest.raises(ValueError, match="home"):
        plg_sandbox.read_paths({"name": "local_x", "sandbox": {"read": [str(place)]}}, cfg)


def test_a_place_outside_the_homes_is_read(cfg, tmp_path_factory, monkeypatch):
    homes, elsewhere = tmp_path_factory.mktemp("homes"), tmp_path_factory.mktemp("srv")
    monkeypatch.setattr(plg_sandbox, "_homes", lambda: [homes])
    assert plg_sandbox.read_paths({"name": "local_x", "sandbox": {"read": [str(elsewhere)]}}, cfg) == [elsewhere.resolve()]
