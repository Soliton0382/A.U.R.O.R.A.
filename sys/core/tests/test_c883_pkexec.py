# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C883 (N176 L1): reached through pkexec, aurora-root serves only Aurora Desktop's window — desk approve, trust,
untrust, rearm, target — and never «--yes» (a process of the session could ask «pkexec aurora-root sign --yes»
behind the same popup the owner answers for «Rendi fidata»)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "script"))
import sys_root as R  # noqa: E402


@pytest.mark.parametrize("argv", [["sign", "--yes"], ["sign"], ["install", "systemd", "--yes"], ["account"],
                                  ["desk", "pair"], ["desk", "approve", "x", "--yes"], ["status"], ["verify"]])
def test_under_pkexec_everything_else_is_refused(argv, monkeypatch, capsys):
    monkeypatch.setenv("PKEXEC_UID", "1000")
    with pytest.raises(SystemExit):
        R.main(argv)
    assert "pkexec: solo desk" in capsys.readouterr().err


@pytest.mark.parametrize("sub", ["approve", "trust", "untrust", "rearm", "target"])
def test_under_pkexec_the_windows_own_actions_pass_the_gate(sub, monkeypatch, capsys):
    monkeypatch.setenv("PKEXEC_UID", "1000")
    monkeypatch.setattr(R, "SHIM", Path("/nonexistent/aurora-root"))
    monkeypatch.setattr(R.os, "geteuid", lambda: 1000)
    with pytest.raises(SystemExit):
        R.main(["desk", sub])                                       # stopped later: not root, in this test
    assert "pkexec: solo desk" not in capsys.readouterr().err


def test_without_pkexec_nothing_changes(monkeypatch, capsys):
    monkeypatch.delenv("PKEXEC_UID", raising=False)
    monkeypatch.setattr(R, "verify", lambda: 0)
    assert R.main(["verify"]) == 0
