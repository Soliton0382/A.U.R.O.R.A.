# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1044, C1045: two calls only Linux has, found by the clean install on the test machines (v0.3.98's preparation).
C1044 the timelapse's ffmpeg started through `nice` (no such program on Windows: the ports' platform test refused
it); C1045 sys_root_sync.main called os.geteuid, which Windows does not have (AttributeError after a signature)."""
import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "script"


@pytest.fixture
def prt_tlmake(cfg):
    from aurora import prt_tlmake as m                  # after the test configuration (it reads it at import)
    return m


def test_ffmpeg_goes_through_nice_where_there_is_one(prt_tlmake, monkeypatch):
    monkeypatch.setattr(prt_tlmake.shutil, "which", lambda n: "/usr/bin/nice")
    assert prt_tlmake._low(["ffmpeg", "-i", "x"]) == (["nice", "-n", "19", "ffmpeg", "-i", "x"], {})
    monkeypatch.setattr(prt_tlmake.shutil, "which", lambda n: None)        # no nice: ffmpeg as it is, never a crash
    assert prt_tlmake._low(["ffmpeg"]) == (["ffmpeg"], {})


def test_on_windows_the_idle_priority_class_instead_of_nice(prt_tlmake, monkeypatch):
    monkeypatch.setattr(prt_tlmake.os, "name", "nt")
    monkeypatch.setattr(subprocess, "IDLE_PRIORITY_CLASS", 0x40, raising=False)
    assert prt_tlmake._low(["ffmpeg"]) == (["ffmpeg"], {"creationflags": 0x40})


def test_the_root_sync_on_a_system_without_root_says_so(monkeypatch, capsys):
    spec = importlib.util.spec_from_file_location("sys_root_sync_c1045", SCRIPT / "sys_root_sync.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.delattr(m.os, "geteuid", raising=False)
    monkeypatch.setattr(m, "write_never", lambda nets: (_ for _ in ()).throw(AssertionError("written")))
    assert m.main() == 0 and "nothing for root to keep" in capsys.readouterr().out
