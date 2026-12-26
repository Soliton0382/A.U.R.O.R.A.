# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1099 (audit 26 Dec): the approval card of «firewall_apply» showed a change id only, not what it changes."""


def test_c1099_the_card_carries_the_plan(cfg, monkeypatch):
    from aurora import agt_loop_call, sec_fwwrite
    monkeypatch.setattr(sec_fwwrite, "get_change", lambda c, i: {"id": i})
    monkeypatch.setattr(sec_fwwrite, "text", lambda ch: f"change {ch['id']}: publish 192.0.2.5:443 to the internet")
    plan = agt_loop_call._firewall_plan(cfg, "security", "firewall_apply", {"change_id": "c42"})
    assert "publish 192.0.2.5:443" in plan
    assert agt_loop_call._firewall_plan(cfg, "notes", "notes_write", {}) == ""

    def missing(c, i):
        raise KeyError(i)
    monkeypatch.setattr(sec_fwwrite, "get_change", missing)
    assert "no such" in agt_loop_call._firewall_plan(cfg, "security", "firewall_revert", {"change_id": "x"})
