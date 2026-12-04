# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C915: the cage's disk limits under another writer and a busy machine (M451). Four causes found under load, all of
the code, not of the tests' margins:
  - C977: the guard's cheap trigger was the free space lost since the last measure (`ref - free`): another writer
    freeing space on the same disk at the same time masked a fast writer (953.9 MB on a budget of 20). Now the falls
    between two looks are summed, the rises never subtracted.
  - C979: an ended process (a zombie: bwrap's child, EACCES on its descriptors) counted as a hidden holder.
  - C978: a long run's measure added the supervisor's list of processes (up to 15 s old) to the cage's tree: an old
    number naming another process by now (a kernel thread, unreadable) counted as a hidden holder, and the other
    writers' bytes stopped a run that wrote nothing («grew by 53.9 MB > 50 MB, 1 holder»)."""
import os
import subprocess
import sys

import pytest

from aurora import prj_longrun_cage as C
from aurora import prj_run_box as B

MB = 1024 * 1024


class _Fs:
    def __init__(self, free_mb, size_mb=100_000, files=1_000_000, ffree=500_000):
        self.f_frsize, self.f_blocks, self.f_bavail = MB, size_mb, free_mb
        self.f_files, self.f_favail = files, ffree


def test_c977_another_writer_freeing_space_no_longer_masks_a_fast_writer(monkeypatch):
    fs = {"v": _Fs(50_000)}
    monkeypatch.setattr(B.os, "statvfs", lambda p: fs["v"])
    monkeypatch.setattr(B, "CONFIRM_S", 0.0)
    used = {"v": 0}
    measured = []

    def measure():
        measured.append(used["v"])
        return used["v"]
    g = B.Guard("/x", 100, measure=measure, base=0)
    fs["v"], used["v"] = _Fs(49_920), 80 * MB          # the project writes 80 MB
    assert g.check() == "" and not measured
    fs["v"] = _Fs(50_220)                              # someone else deletes 300 MB meanwhile
    assert g.check() == "" and not measured
    fs["v"], used["v"] = _Fs(50_170), 130 * MB         # 50 MB more: before, `ref - free` was -170 MB and nothing looked
    assert "grew by 130.0 MB > 100 MB" in g.check() and measured == [130 * MB]


def test_c977_others_writing_are_measured_never_a_reason_to_stop(monkeypatch):
    fs = {"v": _Fs(50_000)}
    monkeypatch.setattr(B.os, "statvfs", lambda p: fs["v"])
    monkeypatch.setattr(B, "CONFIRM_S", 0.0)
    g = B.Guard("/x", 100, measure=lambda: 5 * MB, base=0)
    for _ in range(5):                                 # a churn of 300 MB written and deleted, five times
        fs["v"] = _Fs(49_700)
        assert g.check() == ""                         # measured (5 MB of the project's), not stopped
        fs["v"] = _Fs(50_000)
        assert g.check() == ""
    assert g.left == 95 * MB and g.fell == 0


def _kernel_thread_unreadable() -> bool:
    try:
        os.listdir("/proc/2/fd")
    except PermissionError:
        return True
    except OSError:
        return False
    return False


@pytest.mark.skipif(not sys.platform.startswith("linux") or not _kernel_thread_unreadable(),
                    reason="needs Linux's /proc and a process of another account (kthreadd, PID 2) not readable")
def test_c978_an_old_process_number_is_not_the_run_s(tmp_path):
    w = C.DiskWatch(tmp_path, 10, 0)
    w.pids = [2]                                       # the supervisor's last look: a number reused since
    assert w.measure(tmp_path)[1] >= 1                 # without the cage's process: the old list, as before
    w.proc = subprocess.Popen(["sleep", "5"])
    try:
        assert w.measure(tmp_path) == (0, 0)           # the cage's tree only: nothing held, nobody hidden
    finally:
        w.proc.kill()
        w.proc.wait()


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux's /proc")
def test_c979_an_ended_process_holds_nothing(monkeypatch):
    import time
    from aurora import prj_run_disk as D
    p = subprocess.Popen(["true"])
    for _ in range(200):                               # ended, not yet waited for: a zombie
        if D._zombie(p.pid):
            break
        time.sleep(0.01)
    try:
        assert D._zombie(p.pid) and not D._zombie(os.getpid())
        real = os.listdir
        # bwrap's ended child answers EACCES on its descriptors (measured, M451): the same seen here
        monkeypatch.setattr(D.os, "listdir", lambda d: (_ for _ in ()).throw(PermissionError(d))
                            if d == f"/proc/{p.pid}/fd" else real(d))
        assert D.held([p.pid]) == (0, 0)
    finally:
        p.wait()
