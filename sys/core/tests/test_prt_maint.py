# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🔧 N198: printing hours from the printer's history (each print once, end − begin), the maker's steps with the
user's own intervals (none invented: nothing due until set), ✅ done starts the count again, ⏰ later, a note once
when a check becomes due. Invented prints and hours."""
import pytest

from aurora import prt_maint as M

H = 3600


def hist(*spans, start=1_790_000_000):
    out, t = [], start
    for k, s in enumerate(spans):
        out.append({"task": f"t{start}-{k}", "begin": t, "end": t + s, "result": 1})
        t += s + 60
    return out


def test_hours_from_the_history_each_print_once(cfg):
    assert M.account(cfg, "u", "p1", hist(2 * H, 3 * H)) == 5 * H
    assert M.account(cfg, "u", "p1", hist(2 * H, 3 * H)) == 0                    # the same prints: not again
    bad = [{"task": "x", "begin": 10, "end": 5, "result": 1}, {"task": "y", "begin": None, "end": 5, "result": 1},
           {"task": "z", "begin": 1, "end": 2 + 3600, "result": 0}]                 # still going
    assert M.account(cfg, "u", "p1", bad) == 0
    assert M.state(cfg, "u", "p1", "lan_mqtt")["hours"] == 5.0


def test_nothing_due_until_the_user_sets_an_interval(cfg):
    M.account(cfg, "u", "p1", hist(500 * H))
    st = M.state(cfg, "u", "p1", "lan_mqtt")
    assert [c["key"] for c in st["checks"]] == ["plate", "xy_shafts", "z_axis", "gearbox", "belts", "feeder"]
    assert st["due"] == [] and all(c["every_h"] is None for c in st["checks"]) and st["source"]
    st = M.configure(cfg, "u", "p1", "lan_mqtt", {"start_hours": 100, "checks": {"belts": 50, "own:filtro": 20}})
    assert st["hours"] == 600.0 and st["due"] == []                               # counted from when it was set
    M.account(cfg, "u", "p1", hist(30 * H, start=1_800_000_000))
    assert M.state(cfg, "u", "p1", "lan_mqtt")["due"] == ["own:filtro"]
    M.account(cfg, "u", "p1", hist(25 * H, start=1_810_000_000))
    assert set(M.state(cfg, "u", "p1", "lan_mqtt")["due"]) == {"belts", "own:filtro"}
    st = M.done(cfg, "u", "p1", "lan_mqtt", "belts")
    assert st["due"] == ["own:filtro"]
    st = M.later(cfg, "u", "p1", "lan_mqtt", "own:filtro", 10)
    assert st["due"] == []
    with pytest.raises(M.Invalid):
        M.configure(cfg, "u", "p1", "lan_mqtt", {"checks": {"made_up": 10}})
    with pytest.raises(M.Invalid):
        M.configure(cfg, "u", "p1", "lan_mqtt", {"checks": {"belts": -3}})
    assert M.state(cfg, "u", "p1", "other_driver")["checks"][0]["key"] == "own:filtro"   # no guide: own checks only


def test_a_note_once_when_a_check_becomes_due(cfg, monkeypatch):
    import sys
    from aurora import prt_store, sys_config
    monkeypatch.setattr(sys_config, "get", lambda *a, **k: cfg)   # the API's core reads the configuration at import
    import aurora.api.core  # noqa: F401
    core = sys.modules["aurora.api.core"]
    told = []
    monkeypatch.setattr(prt_store, "get", lambda cfg, u, pid: {"driver": "lan_mqtt", "name": "CC2"})
    monkeypatch.setattr(core, "note", lambda comp, ev, p: told.append((ev, p["text"])))
    M.configure(cfg, "u", "p2", "lan_mqtt", {"checks": {"plate": 10}})
    assert M.after_history(cfg, "u", "p2", hist(4 * H)) == []
    assert M.after_history(cfg, "u", "p2", hist(4 * H, 7 * H)) == ["plate"]
    assert M.after_history(cfg, "u", "p2", hist(4 * H, 7 * H, 2 * H)) == []        # still due: not told again
    assert len(told) == 1 and told[0][0] == "printer.maintenance" and told[0][1].startswith("CC2: ")
    assert told[0][1].endswith("(11 h)")


def test_levelling_every_n_prints(cfg):
    """N192 (owner, 20 Dec): a per-printer count; the Nth print levels, then the count starts again."""
    assert M.level_plan(cfg, "u", "p3") == {"every": 0, "since": 0, "due": False}      # asked each time
    M.set_level_every(cfg, "u", "p3", 3)
    seen = []
    for _ in range(6):
        plan = M.level_plan(cfg, "u", "p3")
        seen.append(plan["due"])
        M.level_counted(cfg, "u", "p3", plan["due"])
    assert seen == [False, False, True, False, False, True]
    M.level_counted(cfg, "u", "p3", True)                                              # levelled by hand: again from 0
    assert M.level_plan(cfg, "u", "p3")["since"] == 0
    with pytest.raises(M.Invalid):
        M.set_level_every(cfg, "u", "p3", 500)
