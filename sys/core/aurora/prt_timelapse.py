# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🎞️ The printer's own timelapses, seen in Aurora (N180 §13 D4-lite). A print started with «timelapse» on (the
Approvals card's `options.timelapse` → the printer's `delay_video`) leaves a video on the printer; its print history
names it, and the printer serves it over the LAN once it is not printing (prt_driver.history, .download; the facts in
docs/local/N180_ricerca.md §8).

    listing(cfg, user, pid)          the prints with a timelapse, newest first; with the printer away, the copies here
    fetch(cfg, user, pid, task)      the video copied into the user's models folder (once), its path
    render(cfg, user, pid, task)     a timelapse left as raw frames made into a video by the printer

The copies live in `usr/<user>/3d_models/.timelapse/<printer>/<task>.mp4` (the models folder: never backed up,
never shared), at most KEEP per printer, the oldest going first. One download at a time in this process.
Not done yet (next step): masking the print head in the frames (N180 D4, «nascondi testina»).
"""
from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path

from aurora import prt_dirs

from . import prt_actions, prt_library, prt_store, sys_config, sys_log
from .prt_driver import PrinterError

log = sys_log.get_logger("printers")
DIR = ".timelapse"
KEEP = 20                                               # videos kept per printer
MOST = 100                                              # prints listed
TASK = re.compile(r"[A-Za-z0-9_-]{1,64}")
PRINTING = ("printing", "paused", "pausing", "stopping")
AURORA = "_aurora"                                      # C1027: `<task>_aurora.mp4`, Aurora's own video (prt_tlmake)
_busy = threading.Lock()


class Busy(RuntimeError):
    """Not now: the printer is printing (it serves no file meanwhile), or another download is running."""


def _folder(cfg: sys_config.Config, user: str | None, pid: str, make: bool = False) -> Path:
    if prt_store.get(cfg, user, pid) is None:
        raise prt_actions.NotFound(pid)
    if not make:
        return prt_library.folder(cfg, user) / DIR / pid
    d = prt_library.ensure(cfg, user) / DIR
    for p in (d, d / pid):                              # 0o770, never setgid (C1024: RestrictSUIDSGID)
        prt_dirs.shared(p)
    return d / pid


def _here(d: Path) -> dict[str, dict]:
    out: dict[str, dict] = {}
    if d.is_dir():
        for v in sorted(d.glob("*.mp4"), key=lambda p: p.stem.endswith(AURORA)):   # the printer's first
            meta = {}
            try:
                meta = json.loads(v.with_suffix(".json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
            meta = meta if isinstance(meta, dict) else {}
            if v.stem.endswith(AURORA):                  # C1027: Aurora's video beside the printer's (prt_tlmake)
                task = v.stem[: -len(AURORA)]
                mine = out.setdefault(task, {**meta, "bytes": v.stat().st_size, "printer_copy": False})
                mine["aurora"] = True
                mine["aurora_s"] = meta.get("duration_s")
            else:
                out[v.stem] = {**meta, "bytes": v.stat().st_size, "printer_copy": True}
    return out


def _item(h: dict, here: dict) -> dict:
    return {"task": h["task"], "name": h.get("name") or "", "begin": h.get("begin"), "end": h.get("end"),
            "result": h.get("result"), "bytes": h.get("bytes"), "duration_s": h.get("duration_s"),
            "ready": bool(h.get("video")), "raw": bool(h.get("frames")),
            "here": bool(here.get(h["task"], {}).get("printer_copy")),
            "aurora": bool(here.get(h["task"], {}).get("aurora")), "aurora_s": here.get(h["task"], {}).get("aurora_s")}


def listing(cfg: sys_config.Config, user: str | None, pid: str) -> dict:
    """{"items", "away", "last"}: from the printer's history when it answers (only prints that recorded something or whose copy
    is here), else the copies already here with `away` set."""
    here = _here(_folder(cfg, user, pid))
    try:
        hist = prt_actions.driver(cfg, user, pid).history()
    except PrinterError as e:                           # away or busy: what Aurora already has
        items = [_item({"task": k, **v, "video": "", "frames": ""}, here) for k, v in here.items()]
        items.sort(key=lambda x: x["begin"] or 0, reverse=True)
        return {"items": items[:MOST], "away": str(e), "last": None}
    ok = [h for h in hist if TASK.fullmatch(h.get("task") or "")]
    items = [_item(h, here) for h in ok if h.get("video") or h.get("frames") or h["task"] in here]
    items.sort(key=lambda x: x["begin"] or 0, reverse=True)
    last = max(ok, key=lambda h: h.get("begin") or 0, default=None)       # the «ready» view: the last job, its end
    known = {i["task"] for i in items}
    items += [_item({"task": k, **v, "video": "", "frames": ""}, here) for k, v in here.items() if k not in known]
    items.sort(key=lambda x: x["begin"] or 0, reverse=True)
    _settle_later(cfg, user, pid)
    return {"items": items[:MOST], "away": None, "last": _item(last, here) if last else None}


def _settle_later(cfg, user, pid) -> None:
    """C1027: Aurora's videos of ended prints made now that the printer answers (in the background)."""
    from . import prt_tlcap, prt_tlmake, sys_context
    if any(c.get("ended") and not c.get("made") for _, c in prt_tlcap.captures(cfg, user, pid)):
        sys_context.start(prt_tlmake.settle, cfg, user, pid, name=f"prt-tlmake-{pid}")


def _entry(drv, task: str) -> dict:
    h = next((x for x in drv.history() if x.get("task") == task), None)
    if h is None:
        raise KeyError(task)
    return h


def video(cfg: sys_config.Config, user: str | None, pid: str, task: str) -> Path:
    """The copy here of a print's timelapse; KeyError when there is none (fetch it first)."""
    if not TASK.fullmatch(task or ""):
        raise KeyError(task)
    v = _folder(cfg, user, pid) / f"{task}.mp4"
    if not v.is_file():
        raise KeyError(task)
    return v


def fetch(cfg: sys_config.Config, user: str | None, pid: str, task: str) -> dict:
    """Copy a print's timelapse from the printer into the user's folder (nothing to do when the copy is here)."""
    if not TASK.fullmatch(task or ""):
        raise KeyError(task)
    d = _folder(cfg, user, pid)
    if (d / f"{task}.mp4").is_file():
        return {"task": task, "bytes": (d / f"{task}.mp4").stat().st_size, "fetched": False}
    drv = prt_actions.driver(cfg, user, pid)
    if drv.status().get("state") in PRINTING:
        raise Busy("the printer is printing: its videos can be copied when the print is over")
    h = _entry(drv, task)
    if not h.get("video"):
        raise KeyError(task)
    if not _busy.acquire(blocking=False):
        raise Busy("another timelapse is being copied: try again in a moment")
    d = _folder(cfg, user, pid, make=True)
    part = d / f"{task}.part"
    try:
        with open(part, "wb") as f:
            n = drv.download(h["video"], f)
        if n <= 0:
            raise PrinterError("the printer sent an empty video")
        os.chmod(part, 0o664)
        part.replace(d / f"{task}.mp4")
        meta = d / f"{task}.json"
        meta.write_text(json.dumps({"name": h.get("name") or "", "begin": h.get("begin"), "end": h.get("end"),
                                    "result": h.get("result"), "duration_s": h.get("duration_s")}), encoding="utf-8")
        os.chmod(meta, 0o664)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    finally:
        _busy.release()
    _trim(d)
    log.info("audit: printer %s timelapse %s copied (%s bytes)", pid, task, n)
    return {"task": task, "bytes": n, "fetched": True}


def _trim(d: Path) -> None:
    vids = sorted(d.glob("*.mp4"), key=lambda p: p.stat().st_mtime)
    for old in vids[:-KEEP]:
        old.unlink(missing_ok=True)
        old.with_suffix(".json").unlink(missing_ok=True)


def render(cfg: sys_config.Config, user: str | None, pid: str, task: str) -> dict:
    """Ask the printer to make the video of a timelapse left as raw frames (only when it is not printing)."""
    if not TASK.fullmatch(task or ""):
        raise KeyError(task)
    drv = prt_actions.driver(cfg, user, pid)
    if drv.status().get("state") in PRINTING:
        raise Busy("the printer is printing: the video can be made when the print is over")
    h = _entry(drv, task)
    if h.get("video"):                                  # made already (by the printer itself, or a click before)
        return {"accepted": False, "ready": True}
    if not h.get("frames"):                             # C1074: listed raw a moment ago, now neither — the printer
        raise Busy("the printer is making this video now: it shows in the list in a few minutes")   # is rendering it
    out = drv.render(h["frames"])
    log.info("audit: printer %s timelapse %s render asked", pid, task)
    return out
