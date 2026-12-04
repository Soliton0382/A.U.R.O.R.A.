# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 stage 4b part (a): how lib_run learns where it runs, and the brake's descriptor (design draft 2 §3, N3, N6;
PRED_N157_4Ba 13a51308).

- The mode («virtual» or «real») and root's sha256 come ONLY from lib_run's arguments, which the runner takes from
  the record root signed (R1b, N6): never from job.json, never from the environment.
- In real mode a job asking for real keys (input «keys») is refused before anything: that path imports the bench's
  p4_measure (the portal's approval clicked by the bench), which must never run on the owner's desktop.
- `brake_armed(fd)`: the read end of a pipe root holds open while the run may go on; root closes its end at the
  brake, at the run's end or when the runner drops. A non-blocking read before every action: EAGAIN = go on; EOF,
  data or a bad descriptor = STOP.
Real mode itself (the owner's desktop: by pid, a fresh config, the checks before every action) is lib_real.py, part
(b); it never prepares the bench."""
from __future__ import annotations

import errno
import os
import re
import time

MODES = ("virtual", "real")
DESKTOP_DO = ("press", "press_each", "read", "wait")    # the verifier's list (verifier.DESKTOP_DO)
SHA = re.compile(r"[0-9a-f]{64}")
NO_DESKTOP = "real mode: the desktop's addresses were not given by the runner"


class ModeRefused(RuntimeError):
    """A run lib_run does not start."""


def add_args(ap) -> None:
    ap.add_argument("--mode", choices=MODES, default="virtual")
    ap.add_argument("--sha256", default="")
    ap.add_argument("--brake-fd", type=int, default=-1)
    ap.add_argument("--expires", type=float, default=0.0)


def check_real(a, jobs: list, now: float | None = None) -> None:
    """Everything real mode needs from its arguments, and the jobs it never runs. Raises ModeRefused."""
    if a.mode != "real":
        return
    if not SHA.fullmatch(a.sha256 or ""):
        raise ModeRefused("real mode: root's sha256 by argument")
    if a.brake_fd < 0:
        raise ModeRefused("real mode: the brake's descriptor by argument")
    if not a.expires or (now if now is not None else time.time()) > a.expires:
        raise ModeRefused("real mode: the record expired before the first step")
    if not isinstance(jobs, list) or len(jobs) != 1:
        raise ModeRefused("real mode: one job")
    j = jobs[0]
    if j.get("input") == "keys":
        raise ModeRefused("real mode: no bench keys (the portal's approval is never clicked on the owner's desktop)")
    if "proc_json" not in j:
        raise ModeRefused("real mode: the procedure's bytes inline")
    import json
    steps = json.loads(j["proc_json"]).get("steps", [])
    if bad := sorted({str(s.get("do")) for s in steps} - set(DESKTOP_DO)):
        raise ModeRefused(f"real mode: not on the real desktop: {', '.join(bad)}")


def expected_sha(a, job: dict) -> str:
    """The sha256 the procedure's bytes must have: the argument's when given (always, from the runner); job.json's
    only in the bench's own virtual runs, never in real mode."""
    if a.sha256:
        return a.sha256
    if a.mode == "real":
        raise ModeRefused("real mode: root's sha256 by argument")
    return job.get("sha256") or ""


def brake_armed(fd: int) -> bool:
    """True = STOP. The descriptor root keeps open while the run may go on."""
    if fd is None or fd < 0:
        return True
    try:
        os.set_blocking(fd, False)
        os.read(fd, 1)
    except BlockingIOError:
        return False
    except OSError as e:
        return e.errno != errno.EAGAIN
    return True                                          # EOF (root closed it) or anything written: stop
