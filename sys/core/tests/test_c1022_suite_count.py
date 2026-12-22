# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1022: the suite's count is read from pytest's own line, not from the last line of the output."""
import subprocess
from pathlib import Path

from aurora import sys_tests


def test_the_count_line_wins_over_a_note_printed_after_it(monkeypatch, tmp_path):
    out = "....F.\nFAILED tests/test_x.py::test_y\n2 failed, 4000 passed, 3 skipped in 900.1s\n"
    note = "aurora: no memory ceiling for the command as a whole here (no delegated cgroup) (C702)\n"

    def fake_run(*a, **k):
        return subprocess.CompletedProcess(a, 1, stdout=out, stderr=note)
    monkeypatch.setattr(sys_tests.subprocess, "run", fake_run)
    r = sys_tests.run_suite(Path(tmp_path))
    assert (r["ok"], r["passed"], r["failed"]) == (False, 4000, 2)
    assert r["summary"].startswith("2 failed")
