# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""A 3D printer seen through one vendor-neutral interface (N180; docs/local/N180_ricerca.md §6): the families on a
LAN (an MQTT family, later OctoPrint, Moonraker, PrusaLink…) all cover the same operations, so the API and the page
speak only this. A driver is core code, signed: a forged plugin never gets a printer.

The state a driver gives (`status`) is the same for every family:
  {"state": idle|printing|paused|pausing|stopping|finished|busy|error|unknown, "progress": 0–100 or None,
   "file", "layer", "layers", "remaining_s", "elapsed_s", "temps": {"nozzle", "nozzle_target", "bed", "bed_target", "chamber"},
   "camera": bool or None, "lan_only": bool or None,
   "slots": the multi-material unit's slots (Driver.slots) or None}
A pause or a resume is a command accepted, its effect observed in the state (a resume took 122 s on the real
family, N180_ricerca §1): never a blocking call.

`session(user, rec, code)` keeps one driver per printer, shared by the requests (the printer accepts about 4 MQTT
clients in all: one is Aurora's), replaced when the record changes and closed by the driver itself when idle.
"""
from __future__ import annotations

import hashlib
import threading

STATES = ("idle", "printing", "paused", "pausing", "stopping", "finished", "busy", "error", "unknown")


class PrinterError(RuntimeError):
    """The printer answered no, or did not answer; `code` is the family's error code when it gave one."""

    def __init__(self, text: str, code: int | None = None):
        super().__init__(text)
        self.code = code


class Unreachable(PrinterError):
    """Nothing answered at the printer's address from this server (asleep, another network, a cloud installation)."""


def sent_or_pending(call) -> dict:
    """C1067: a command the printer carries out before answering (stop parks the head: seen 23 Dec, the print stopped
    all the same). No answer in time = sent, «pending», not an error; a refusal with a code, or no connection, raises."""
    try:
        call()
    except Unreachable:
        raise
    except PrinterError as e:
        if e.code is not None:
            raise
        return {"accepted": True, "pending": True}
    return {"accepted": True}


class Driver:
    """The interface. `ip` is the address already checked by prt_net (the driver never resolves a name)."""

    name = ""
    label = ""

    def __init__(self, ip: str, serial: str = "", code: str = "", ports: dict | None = None):
        self.ip, self.serial, self.code = ip, serial, code
        self.ports = dict(ports or {})

    def probe(self, timeout: float = 3.0) -> dict:
        """Reachable from this server? {"reachable", "how", "serial", "lan_only", "code_on", "auth", "detail"}."""
        raise NotImplementedError

    def status(self) -> dict:
        raise NotImplementedError

    def slots(self, fresh: bool = False) -> list[dict] | None:
        """The multi-material unit's slots, read from the printer: [{"slot", "unit", "tray", "loaded", "material",
        "hex", "name", "brand", "active"}], None when the family or the printer has no unit (owner, 20 Dec)."""
        return None

    def files(self) -> list[dict]:
        """[{"name", "size", "layers", "print_s"}] on the printer's own storage."""
        raise NotImplementedError

    def start(self, name: str, slot_map: list[dict] | None = None, options: dict | None = None) -> dict:
        """Print a file already on the printer; `slot_map` maps each tool to a slot of the multi-material unit."""
        raise NotImplementedError

    def pause(self) -> dict:
        raise NotImplementedError

    def resume(self) -> dict:
        raise NotImplementedError

    def stop(self) -> dict:
        raise NotImplementedError

    def camera(self, on: bool = True) -> dict:
        """Switch the camera; {"on", "url"} — the URL is on the LAN, for the server to read, never handed to a page."""
        raise NotImplementedError

    def light(self, on: bool = True) -> dict:
        """Switch the printer's light; {"on"}. Nothing moves, nothing heats."""
        raise NotImplementedError

    def snapshot(self, timeout: float = 5.0) -> bytes:
        """One JPEG frame of the printer's camera, read by the server (the page gets the frame, never the URL)."""
        raise NotImplementedError

    def frames(self, timeout: float = 5.0):
        """The camera's JPEG frames one after the other on one connection (prt_stream, the live view)."""
        raise NotImplementedError

    def history(self) -> list[dict]:
        """[{"task", "name", "begin", "end", "result", "video_status", "video", "frames", "bytes", "duration_s"}]: the
        prints the printer remembers, each with its own timelapse when it recorded one (N180 D4)."""
        raise NotImplementedError

    def download(self, name: str, dest, limit: int = 0, head_s: float = 3.0) -> int:
        """A file of the printer (a timelapse by the `video` the history gives) into the open binary `dest`."""
        raise NotImplementedError

    def render(self, frames: str) -> dict:
        """Make the video of a timelapse left as raw frames on the printer (not a physical action)."""
        raise NotImplementedError

    def upload(self, path, name: str) -> dict:
        """Send a file to the printer (N180 phase B: prt_actions.upload, from a print job)."""
        raise NotImplementedError

    def close(self) -> None:
        pass


def drivers() -> dict[str, type[Driver]]:
    from . import prt_lanmqtt
    return {prt_lanmqtt.LanMqtt.name: prt_lanmqtt.LanMqtt}


PORTS: dict[str, dict] = {}         # per driver: ports other than the family's (only the tests' fake printer)
_sessions: dict[tuple, tuple[str, Driver]] = {}
_lock = threading.Lock()


def _stamp(rec: dict, code: str) -> str:
    raw = "|".join(str(rec.get(k) or "") for k in ("driver", "address", "host", "serial")) + "|" + code
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def make(rec: dict, ip: str, code: str) -> Driver:
    cls = drivers().get(str(rec.get("driver") or ""))
    if cls is None:
        raise PrinterError("unknown driver")
    return cls(ip, str(rec.get("serial") or ""), code, PORTS.get(cls.name))


def session(user: str | None, rec: dict, ip: str, code: str) -> Driver:
    """The one driver of `user`'s printer `rec`: the same object while the record is the same."""
    key, stamp = (user or "", rec["id"]), _stamp(rec, code) + ip
    with _lock:
        hit = _sessions.get(key)
        if hit and hit[0] == stamp:
            return hit[1]
        if hit:
            hit[1].close()
        drv = make(rec, ip, code)
        _sessions[key] = (stamp, drv)
        return drv


def forget(user: str | None, printer_id: str) -> None:
    with _lock:
        hit = _sessions.pop((user or "", printer_id), None)
    if hit:
        hit[1].close()


def close_all() -> None:
    with _lock:
        items = list(_sessions.values())
        _sessions.clear()
    for _, d in items:
        d.close()
