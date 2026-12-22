# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""📺 The printer's camera live in Aurora (N180, owner 20 Dec: «il live view in aurora deve essere un live, non un
fotogramma al secondo»): the server reads the printer's MJPEG on ONE connection and hands every viewer the latest
frame (GET /v1/aurora/printers/{pid}/stream, multipart/x-mixed-replace). The page never sees the printer's address.

- one relay per printer, shared by all the pages watching it, at most MOST_FPS frames a second and MOST_VIEWERS viewers;
- the printer's connection closes LINGER_S after the last viewer left (the printer allows few video connections: its
  own app, the slicer — how many exactly is not measured on the real one);
- while a relay runs, prt_camera.frame and Aurora's own timelapse frames (prt_tlcap) take its latest frame: no second
  connection to the camera.
"""
from __future__ import annotations

import threading
import time

from . import sys_log

log = sys_log.get_logger("printers")
MOST_FPS = 15.0
MOST_VIEWERS = 6
LINGER_S = 5.0
_relays: dict[tuple, "Relay"] = {}
_guard = threading.Lock()


class Full(RuntimeError):
    """Too many viewers of this printer's camera now."""


class Relay:
    def __init__(self, key: tuple, opener):
        self.key, self.opener = key, opener
        self.frame: bytes | None = None
        self.at, self.seq, self.viewers, self.left = 0.0, 0, 0, time.monotonic()
        self.error: str | None = None
        self.done = False
        self.cond = threading.Condition()
        self.thread = threading.Thread(target=self._run, daemon=True, name=f"prt-stream-{key[1]}")

    def _run(self) -> None:
        gap = 1.0 / MOST_FPS
        try:
            gen = self.opener()
            try:
                for jpg in gen:
                    now = time.monotonic()
                    with self.cond:
                        if self.viewers == 0 and now - self.left > LINGER_S:
                            break
                        if now - self.at < gap:                 # the fps cap: frames in between are skipped
                            continue
                        self.frame, self.at, self.seq = jpg, now, self.seq + 1
                        self.cond.notify_all()
            finally:
                gen.close()
        except Exception as e:                                  # the printer away, the camera off: viewers told
            self.error = f"{type(e).__name__}: {e}"[:200]
            log.info("printer %s: live view ended (%s)", self.key[1], type(e).__name__)
        finally:
            with _guard:
                if _relays.get(self.key) is self:
                    _relays.pop(self.key)
            with self.cond:
                self.done = True
                self.cond.notify_all()

    def wait(self, seq: int, timeout: float = 5.0) -> tuple[int, bytes | None, bool]:
        """(seq, frame, ended): the next frame after `seq`, or None when none came within `timeout`."""
        with self.cond:
            self.cond.wait_for(lambda: self.seq != seq or self.done, timeout)
            new = self.seq != seq
            return self.seq, self.frame if new else None, self.done and not new

    def leave(self) -> None:
        with self.cond:
            self.viewers = max(0, self.viewers - 1)
            if self.viewers == 0:
                self.left = time.monotonic()


def join(user: str | None, pid: str, opener) -> Relay:
    """A viewer of the printer's camera: the relay running for it, or a new one (`opener()` gives the frames)."""
    key = (user or "", pid)
    with _guard:
        r = _relays.get(key)
        if r is None or r.done:
            r = _relays[key] = Relay(key, opener)
            r.thread.start()
        with r.cond:
            if r.viewers >= MOST_VIEWERS:
                raise Full(f"at most {MOST_VIEWERS} live views of one printer")
            r.viewers += 1
    return r


def latest(user: str | None, pid: str, fresh_s: float = 2.0) -> bytes | None:
    """The running relay's latest frame when it is fresh (prt_camera: no second connection), else None."""
    r = _relays.get((user or "", pid))
    if r is None or r.done or r.frame is None or time.monotonic() - r.at > fresh_s:
        return None
    return r.frame


def multipart(jpg: bytes) -> bytes:
    return b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(jpg)).encode() + b"\r\n\r\n" + jpg + b"\r\n"
