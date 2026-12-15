# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1005: root's venv line in the health check is computed at most every VENV_EVERY_S, not on every poll."""
from types import SimpleNamespace

from aurora import plg_rootvenv, sys_health


def test_the_venv_line_is_kept_between_polls_and_taken_again_after(monkeypatch):
    calls = []
    monkeypatch.setattr(plg_rootvenv, "health_line", lambda cfg: calls.append(1) or ("ok", f"line {len(calls)}", ""))
    monkeypatch.setattr(sys_health, "_venv_cache", {})
    cfg = SimpleNamespace(root="/x")
    first = sys_health.venv_line_cached(cfg, now=1000.0)
    assert sys_health.venv_line_cached(cfg, now=1000.0 + sys_health.VENV_EVERY_S - 1) == first
    assert len(calls) == 1
    later = sys_health.venv_line_cached(cfg, now=1000.0 + sys_health.VENV_EVERY_S + 1)
    assert len(calls) == 2 and later != first


def test_none_where_there_is_no_root_venv_is_kept_too(monkeypatch):
    calls = []
    monkeypatch.setattr(plg_rootvenv, "health_line", lambda cfg: calls.append(1) or None)
    monkeypatch.setattr(sys_health, "_venv_cache", {})
    cfg = SimpleNamespace(root="/port")
    assert sys_health.venv_line_cached(cfg, now=5.0) is None
    assert sys_health.venv_line_cached(cfg, now=6.0) is None and len(calls) == 1
