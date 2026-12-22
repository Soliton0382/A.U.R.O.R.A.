# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🎞️ Aurora's own frames of a print (C1027): the printer's timelapse is one frame per layer at 30 fps (51 layers =
1.7 s) and its last frame has the head over the part; after the end the bed goes down. Aurora keeps a few frames of
the camera (prt_camera, the same shared read as the page's), above all the last layers, and one at the change from
printing to anything else — before the bed has gone down —, then prt_tlmake makes her own video beside the printer's.

No daemon of its own. The hooks are where the state is already read:
    begin(cfg, user, pid, file)       prt_actions.approved_start: a print Aurora started is followed from the start
    observe(cfg, user, pid, status)   every state read of the page (GET …/status) and aurora-rem's round
                                      (POST /v1/aurora/printers/watch: only printers with a capture open)
Near the end (progress ≥ NEAR %, or the last layer) a short-lived thread follows that print every FOLLOW_S until it
ends and AFTER frames more: it stops by itself. Everything is on disk (`3d_models/.timelapse/<printer>/.aurora/<key>/`):
after a restart, or a night with Aurora off, the next read carries on, and a print that ended meanwhile is closed
with the frames it has.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from . import prt_store, sys_config, sys_log

log = sys_log.get_logger("printers")
DIR = ".aurora"
PRINTING = ("printing", "paused", "pausing")
NEAR = 97                                              # % from which the follower takes a frame every FOLLOW_S
FOLLOW_S = 2.0
MID_GAP_S = 30.0                                       # before NEAR: at most one frame each 30 s, one per layer
MOST_MID = 400                                         # frames before NEAR, at most
AFTER = 4                                              # frames after the end (the part, then the bed going down)
FOLLOW_MOST_S = 3 * 3600                               # a follower never lives longer than this
_following: dict[tuple, threading.Thread] = {}
_locks: dict[tuple, threading.Lock] = {}
_guard = threading.Lock()


def root(cfg: sys_config.Config, user: str | None, pid: str, make: bool = False) -> Path:
    from . import prt_timelapse
    d = prt_timelapse._folder(cfg, user, pid, make=make) / DIR
    if make:
        d.mkdir(exist_ok=True, mode=0o770)             # never setgid (C1024)
    return d


def _load(d: Path) -> dict | None:
    try:
        v = json.loads((d / "capture.json").read_text(encoding="utf-8"))
        return v if isinstance(v, dict) else None
    except (OSError, ValueError):
        return None


def _save(d: Path, cap: dict) -> None:
    tmp = d / "capture.json.tmp"
    tmp.write_text(json.dumps(cap, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o664)
    os.replace(tmp, d / "capture.json")


def captures(cfg: sys_config.Config, user: str | None, pid: str) -> list[tuple[Path, dict]]:
    """Every capture of this printer, oldest first."""
    d = root(cfg, user, pid)
    if not d.is_dir():
        return []
    out = [(c, _load(c)) for c in sorted(d.iterdir()) if c.is_dir() and not c.name.startswith(".")]
    return [(c, v) for c, v in out if v is not None]


def _open(cfg, user, pid) -> tuple[Path, dict] | None:
    return next(((c, v) for c, v in reversed(captures(cfg, user, pid)) if not v.get("ended")), None)


def begin(cfg: sys_config.Config, user: str | None, pid: str, file: str) -> tuple[Path, dict]:
    """A capture for a print of `file` (the one open for the same file is kept)."""
    got = _open(cfg, user, pid)
    if got and got[1].get("file") == file:
        return got
    if got:
        _end(got[0], got[1])
    key = f"a{int(time.time())}"
    d = root(cfg, user, pid, make=True) / key
    d.mkdir(exist_ok=True, mode=0o770)
    cap = {"key": key, "file": file, "began": time.time(), "frames": [], "ended": None, "task": None, "made": None}
    _save(d, cap)
    _light(cfg, user, pid, True)
    log.info("printer %s: Aurora's frames of %s begin (%s)", pid, file, key)
    return d, cap


def _light(cfg, user, pid, on: bool) -> None:
    """The light on while it prints, off after the last frames (owner, 20 Dec), when the printer asks it (light_auto)."""
    from . import prt_actions
    try:
        if (prt_store.get(cfg, user, pid) or {}).get("light_auto"):
            prt_actions.light(cfg, user, pid, on)
    except Exception as e:                              # a light is never worth a lost capture
        log.warning("printer %s: light %s failed: %s", pid, "on" if on else "off", e)


def _end(d: Path, cap: dict) -> None:
    cap["ended"] = time.time()
    _save(d, cap)


def _snap(cfg, user, pid, d: Path, cap: dict, st: dict, after: bool) -> bool:
    from . import prt_camera
    try:
        data = prt_camera.frame(cfg, user, pid)
    except Exception as e:                             # no camera now: the print goes on, so does the capture
        log.info("printer %s: no frame (%s)", pid, type(e).__name__)
        return False
    n = len(cap["frames"]) + 1
    f = d / f"f{n:05d}.jpg"
    f.write_bytes(data)
    os.chmod(f, 0o664)
    cap["frames"].append({"n": n, "t": time.time(), "layer": st.get("layer"), "layers": st.get("layers"),
                          "progress": st.get("progress"), "state": st.get("state"), "after": after})
    _save(d, cap)
    return True


def near(st: dict) -> bool:
    try:
        if float(st.get("progress") or 0) >= NEAR:
            return True
        layers, layer = int(st.get("layers") or 0), int(st.get("layer") or 0)
        return layers > 0 and layer >= layers - 1
    except (TypeError, ValueError):
        return False


def observe(cfg: sys_config.Config, user: str | None, pid: str, st: dict, follower: bool = False) -> None:
    """One state read: open, add a frame, close. Never raises (a hook must not break the page)."""
    with _lock(user, pid):
        try:
            _observe(cfg, user, pid, st or {}, follower)
        except Exception:
            log.exception("printer %s: capture", pid)
    if not follower:                                     # N194: the camera watch (its own thread, never waited for)
        from . import prt_watch
        prt_watch.observe(cfg, user, pid, st or {})


def _lock(user, pid) -> threading.Lock:
    with _guard:
        return _locks.setdefault((user or "", pid), threading.Lock())


def _alive(user, pid) -> bool:
    t = _following.get((user or "", pid))
    return t is not None and t.is_alive()


def _observe(cfg, user, pid, st: dict, follower: bool) -> None:
    printing = st.get("state") in PRINTING
    got = _open(cfg, user, pid)
    if not printing:
        if got and (follower or not _alive(user, pid)):   # the follower closes what it follows
            d, cap = got
            if not follower or sum(1 for f in cap["frames"] if f.get("after")) < AFTER:
                _snap(cfg, user, pid, d, cap, st, after=True)
            if not follower or sum(1 for f in cap["frames"] if f.get("after")) >= AFTER:
                _end(d, cap)                            # the video: at the next round or look at the Timelapse tab
                _light(cfg, user, pid, False)
        return
    if not st.get("file"):
        return
    if not got or got[1].get("file") != st.get("file"):
        got = begin(cfg, user, pid, st["file"])
    d, cap = got
    last = cap["frames"][-1] if cap["frames"] else None
    gap = time.time() - (last["t"] if last else 0)
    if near(st):
        if gap >= FOLLOW_S * 0.8:
            _snap(cfg, user, pid, d, cap, st, after=False)
        if not follower:
            _follow(cfg, user, pid)
    elif st.get("state") == "printing" and gap >= MID_GAP_S and len(cap["frames"]) < MOST_MID \
            and (last is None or last.get("layer") != st.get("layer")):
        _snap(cfg, user, pid, d, cap, st, after=False)


def _follow(cfg, user, pid) -> None:
    key = (user or "", pid)
    with _guard:
        t = _following.get(key)
        if t is not None and t.is_alive():
            return
        t = threading.Thread(target=_follower, args=(cfg, user, pid), daemon=True, name=f"prt-follow-{pid}")
        _following[key] = t
    t.start()


def _follower(cfg, user, pid) -> None:
    """The last minutes of a print, every FOLLOW_S, then AFTER frames more; ends by itself."""
    from . import prt_actions, sys_context
    end = time.monotonic() + FOLLOW_MOST_S
    with sys_context.acting_as(user):
        while time.monotonic() < end:
            try:
                st = prt_actions.status(cfg, user, pid)
            except Exception as e:                      # the printer away: the next read of the page or round
                log.info("printer %s: follower stops (%s)", pid, type(e).__name__)
                return
            observe(cfg, user, pid, st, follower=True)
            if _open(cfg, user, pid) is None:
                return
            time.sleep(FOLLOW_S)


def watch(cfg: sys_config.Config, user: str | None) -> dict:
    """aurora-rem's round for one user: the printers with a capture open are read once (and closed when the print is
    over), the ended ones not made yet are made. Printers with nothing open are not contacted."""
    from . import prt_actions, prt_tlmake
    read = made = 0
    for rec in prt_store.mine(cfg, user):
        pid = rec["id"]
        try:
            caps = captures(cfg, user, pid)
        except Exception:
            continue
        if any(not v.get("ended") for _, v in caps):
            try:
                observe(cfg, user, pid, prt_actions.status(cfg, user, pid))
                read += 1
            except Exception as e:
                log.info("printer %s: round, not read (%s)", pid, type(e).__name__)
        if any(v.get("ended") and not v.get("made") for _, v in caps):
            made += prt_tlmake.settle(cfg, user, pid)
    return {"read": read, "made": made}
