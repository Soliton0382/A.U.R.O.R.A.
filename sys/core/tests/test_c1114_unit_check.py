# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1114 (audit 26 Dec): a unit could run as the installation's owner (a sudoer) or another account not root, and
pull in any unit (emergency.target) — root checked «not root» only."""
import os
import pwd


def test_c1114_only_aurora_s_units_are_pulled_in():
    from aurora import sys_unit_check as U
    ok = [("Wants", "aurora-llm.service network-online.target"), ("WantedBy", "aurora.target"), ("After", "x.service")]
    assert U.pull_problems("a.service", ok) == []
    bad = U.pull_problems("a.service", [("OnFailure", "emergency.target"), ("Wants", "sshd.service")])
    assert len(bad) == 2 and "emergency.target" in bad[0]


def test_c1114_the_account_is_the_state_folder_s_owner_and_not_the_installation_s(tmp_path):
    from aurora import sys_unit_check as U
    me = pwd.getpwuid(os.getuid()).pw_name
    state = tmp_path / "status"
    state.mkdir()
    assert "owner" in U.account_problem(me, state, tmp_path)          # the installation's owner: refused
    assert "cannot be checked" in U.account_problem("no-such-account-xyz", state, tmp_path)
    assert "root" in U.account_problem("root", state, tmp_path)
