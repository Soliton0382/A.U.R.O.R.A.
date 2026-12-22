# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""📷 The camera of a user's printer, seen in Aurora (N180 §13 D4-lite): the server reads one JPEG frame of the
printer's stream (prt_driver.snapshot) and hands the page the frame, never the printer's address or the stream's URL.

One frame per printer at most every EVERY_S, shared by every page open on it, and one read at a time per printer:
the printer accepts few video connections (its own app, the slicer), so a page refreshing every second or two costs
one short connection, not a stream held open. Switching the camera on is one command (1042), no physical action.
"""
from __future__ import annotations

import threading
import time

from . import prt_actions, sys_config, sys_log

log = sys_log.get_logger("printers")
EVERY_S = 1.0                                           # a frame younger than this is served again
MOST = 32                                               # printers with a frame kept in memory
_frames: dict[tuple, tuple[float, bytes]] = {}
_locks: dict[tuple, threading.Lock] = {}
_guard = threading.Lock()


def _lock(key: tuple) -> threading.Lock:
    with _guard:
        if key not in _locks and len(_locks) >= MOST:
            _locks.pop(next(iter(_locks)))
        return _locks.setdefault(key, threading.Lock())


def frame(cfg: sys_config.Config, user: str | None, pid: str) -> bytes:
    """The latest JPEG of the user's printer `pid` (another user's printer: prt_actions.NotFound)."""
    from . import prt_stream
    live = prt_stream.latest(user, pid)                  # the live view runs: its frame, no second connection
    if live is not None:
        return live
    key = (user or "", pid)
    with _lock(key):
        hit = _frames.get(key)
        if hit and time.monotonic() - hit[0] < EVERY_S:
            return hit[1]
        data = prt_actions.driver(cfg, user, pid).snapshot(4.0)
        with _guard:
            _frames.pop(key, None)
            if len(_frames) >= MOST:
                _frames.pop(next(iter(_frames)))
            _frames[key] = (time.monotonic(), data)
        return data


def switch_on(cfg: sys_config.Config, user: str | None, pid: str) -> dict:
    """The printer's camera on (its stream only: nothing moves, nothing heats). The stream's URL stays here."""
    out = prt_actions.driver(cfg, user, pid).camera(True)
    log.info("audit: printer %s camera on", pid)
    return {"on": bool(out.get("on"))}
