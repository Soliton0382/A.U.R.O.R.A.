# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1010: a slow «is this plugin on?» of the routines' tick leaves in the log where its thread was, every
PLUGIN_SLOW_S (at most three photos), then the other threads once; a fast one leaves nothing."""
import logging
import time


def _routines(cfg, monkeypatch):
    from test_tick_counter import _routines as imported          # the app's own import order (svc_api)
    return imported(cfg, monkeypatch)


def _slow_lookup(seconds):
    def plugin_on(host, name):
        time.sleep(seconds)                                       # where the photo must find the thread
        return True
    return plugin_on


def test_a_slow_answer_is_photographed_and_a_fast_one_is_not(cfg, monkeypatch, caplog):
    R = _routines(cfg, monkeypatch)
    from aurora import plg_access
    monkeypatch.setattr(R, "plugin_host", lambda: object())
    monkeypatch.setattr(R, "PLUGIN_SLOW_S", 0.1)
    monkeypatch.setattr(R, "log", logging.getLogger("test-c1010"))   # the API's logger does not propagate
    monkeypatch.setattr(plg_access, "plugin_on", _slow_lookup(0.45))
    with caplog.at_level(logging.WARNING, logger="test-c1010"):
        assert R._plugin_on("casa") is True
    said = [r.getMessage() for r in caplog.records]
    photos = [m for m in said if "plugin-on «casa» at" in m]
    assert len(photos) == 3 and all("_slow_lookup" in m or "plugin_on" in m for m in photos)
    assert any("the API's threads" in m for m in said)
    caplog.clear()
    monkeypatch.setattr(plg_access, "plugin_on", _slow_lookup(0.0))
    with caplog.at_level(logging.WARNING, logger="test-c1010"):
        R._plugin_on("casa")
    time.sleep(0.25)
    assert not [r for r in caplog.records if "plugin-on" in r.getMessage()]
