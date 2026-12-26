# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🎞️ Aurora's own timelapse of a print (C1027), made from prt_tlcap's frames and, when the printer recorded one, the
printer's own video (one frame per layer):

- frames per second chosen from the count, so the video lasts between SHORTEST_S and LONGEST_S;
- at the end HOLD_S on the last frame where the part shows: the first one taken once the print was over (the head
  moved away, the bed not yet down), else the last one;
- ffmpeg at the lowest priority (`nice`; the idle class on Windows) and one thread; the printer's file is never changed: Aurora's sits beside it,
  `3d_models/.timelapse/<printer>/<task>_aurora.mp4` (`a<time>_aurora.mp4` while the printer's history has not named
  the print), and the Timelapse tab prefers it.

    settle(cfg, user, pid)     every ended capture not made yet: linked to the printer's print (its history), the
                               printer's video copied first when it has one, then made. Safe to call again: a
                               capture is made once; one at a time in this process.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from . import sys_config, sys_log

log = sys_log.get_logger("printers")
SHORTEST_S, LONGEST_S, HOLD_S = 5.0, 30.0, 2.0
NATURAL_FPS, MOST_FPS = 30.0, 60.0                     # the printer's own rate; the most Aurora uses
WAIT_PRINTER_S = 30 * 60                               # the printer's history not readable: made alone after this
FFMPEG_S = 900
_one = threading.Lock()


def fps_for(n: int) -> float:
    """Frames per second for `n` frames: at least SHORTEST_S of video, at most LONGEST_S, at most MOST_FPS."""
    if n <= 0:
        return 1.0
    seconds = min(max(n / NATURAL_FPS, SHORTEST_S), LONGEST_S)
    return round(min(max(n / seconds, 0.5), MOST_FPS), 3)


def hold_frame(frames: list[dict]) -> dict | None:
    """The frame to stop on: the first taken after the print ended (or at 100 %), else the last one."""
    for f in frames:
        if f.get("after") or (f.get("progress") or 0) >= 100:
            return f
    return frames[-1] if frames else None


def _size(jpg: Path) -> tuple[int, int]:
    from PIL import Image
    with Image.open(jpg) as im:
        w, h = im.size
    return max(2, w // 2 * 2), max(2, h // 2 * 2)


def _fit(src: Path, dst: Path, size: tuple[int, int]) -> None:
    from PIL import Image
    with Image.open(src) as im:
        im = im.convert("RGB")
        im.thumbnail(size)
        out = Image.new("RGB", size, (0, 0, 0))
        out.paste(im, ((size[0] - im.width) // 2, (size[1] - im.height) // 2))
        out.save(dst, "JPEG", quality=90)


def _low(cmd: list[str]) -> tuple[list[str], dict]:
    """ffmpeg at the lowest CPU priority: `nice` where the system has it; Windows has no `nice` (C1044: the ports'
    platform test refused it), there the process is created in the idle priority class instead."""
    if os.name == "nt":
        return cmd, {"creationflags": getattr(subprocess, "IDLE_PRIORITY_CLASS", 0)}
    return (["nice", "-n", "19", *cmd] if shutil.which("nice") else cmd), {}


def _run(cmd: list[str]) -> None:
    argv, extra = _low(cmd)
    r = subprocess.run(argv, capture_output=True, timeout=FFMPEG_S, **extra)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode("utf-8", "replace")[-400:])


def make(cap_dir: Path, cap: dict, out: Path, printer_video: Path | None = None) -> dict:
    """The video of one capture into `out` (an .mp4); its numbers."""
    frames = [f for f in cap.get("frames") or [] if (cap_dir / f"f{f['n']:05d}.jpg").is_file()]
    hold = hold_frame(frames)
    if printer_video is not None:                      # the printer's layers already: only the finished part after it
        # (C1040: frames from 90 % on replayed the last layers after the printer's own video had shown them)
        own = [hold] if hold is not None and (hold.get("after") or (hold.get("progress") or 0) >= 100) else []
    else:
        own = [f for f in frames if hold is None or f["n"] <= hold["n"]]
    if not own and printer_video is None:
        raise ValueError("no frames")
    tmp = Path(tempfile.mkdtemp(prefix="aurora-tl-"))
    try:
        size = _size(cap_dir / f"f{own[0]['n']:05d}.jpg") if own else (1280, 720)
        seq = []
        if printer_video is not None:
            w, h = size
            _run(["ffmpeg", "-nostdin", "-loglevel", "error", "-threads", "1", "-i", str(printer_video), "-vf",
                  f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2",
                  "-q:v", "3", str(tmp / "p%05d.jpg")])
            seq += sorted(tmp.glob("p*.jpg"))
        for f in own:
            dst = tmp / f"a{f['n']:05d}.jpg"
            _fit(cap_dir / f"f{f['n']:05d}.jpg", dst, size)
            seq.append(dst)
        if not seq:
            raise ValueError("no frames")
        most = int(LONGEST_S * MOST_FPS)
        if len(seq) > most:                            # very tall prints: evenly fewer frames, never longer than 30 s
            seq = [seq[round(k * (len(seq) - 1) / (most - 1))] for k in range(most)]
        fps = fps_for(len(seq))
        last = (tmp / f"a{hold['n']:05d}.jpg") if hold and (tmp / f"a{hold['n']:05d}.jpg").is_file() else seq[-1]
        seq += [last] * max(1, round(fps * HOLD_S))
        lst = tmp / "seq"
        lst.mkdir()
        for k, p in enumerate(seq):
            os.link(p, lst / f"{k:06d}.jpg")
        part = out.with_name(out.name + ".part")
        base = ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-threads", "1", "-framerate", str(fps),
                "-i", str(lst / "%06d.jpg"), "-vf", "format=yuv420p", "-threads", "1", "-movflags", "+faststart",
                "-f", "mp4"]
        try:
            _run(base + ["-c:v", "libx264", "-preset", "veryfast", "-crf", "24", str(part)])
        except RuntimeError:                           # an ffmpeg without x264
            _run(base + ["-c:v", "mpeg4", "-q:v", "4", str(part)])
        os.chmod(part, 0o664)
        os.replace(part, out)
        return {"frames": len(seq), "fps": fps, "seconds": round(len(seq) / fps, 1), "hold": hold and hold["n"],
                "own": len(own),
                "printer_video": printer_video is not None}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _link(cap: dict, hist: list[dict], taken: set) -> dict | None:
    """The printer's print this capture followed: same file name, the newest not taken by another capture."""
    name = cap.get("file") or ""
    stem = name.rsplit("/", 1)[-1]
    cands = [h for h in hist if h.get("task") and h["task"] not in taken
             and (h.get("name") == name or h.get("name", "").rsplit("/", 1)[-1] == stem)]
    return max(cands, key=lambda h: h.get("begin") or 0, default=None)


def settle(cfg: sys_config.Config, user: str | None, pid: str) -> int:
    """Make every ended capture of this printer not made yet; how many were made."""
    from . import prt_actions, prt_tlcap, prt_timelapse
    from .prt_driver import PrinterError
    if not _one.acquire(blocking=False):
        return 0
    made = 0
    try:
        caps = [(d, c) for d, c in prt_tlcap.captures(cfg, user, pid) if c.get("ended") and not c.get("made")]
        if not caps:
            return 0
        try:
            drv = prt_actions.driver(cfg, user, pid)
            hist = None if drv.status().get("state") in prt_timelapse.PRINTING else drv.history()
        except (PrinterError, OSError, prt_actions.NotFound) as e:
            log.info("printer %s: history not read (%s)", pid, type(e).__name__)
            hist = None
        folder = prt_timelapse._folder(cfg, user, pid, make=True)
        taken = {c.get("task") for _, c in prt_tlcap.captures(cfg, user, pid) if c.get("task")}
        for d, cap in caps:
            h = _link(cap, hist, taken) if hist is not None else None
            young = time.time() - cap["ended"] < WAIT_PRINTER_S
            if young and (h is None or h.get("video_status") == 1 or (h.get("frames") and not h.get("video"))):
                continue                               # not named yet, or its video still raw frames: later
            video = None
            if h is not None:
                cap["task"] = h["task"]
                taken.add(h["task"])
                if h.get("video"):
                    try:
                        prt_timelapse.fetch(cfg, user, pid, h["task"])
                    except (prt_timelapse.Busy, PrinterError, KeyError, OSError) as e:
                        log.info("printer %s: its video not copied (%s): Aurora's frames only", pid, e)
                    v = folder / f"{h['task']}.mp4"
                    video = v if v.is_file() else None
            name = cap["task"] or cap["key"]
            if not prt_timelapse.TASK.fullmatch(str(name)):    # C1087 (audit 26 Dec): a file name, never a path
                log.warning("printer %s: a task id that is not a name (%r): skipped", pid, str(name)[:80])
                continue
            try:
                info = make(d, cap, folder / f"{name}_aurora.mp4", video)
            except Exception as e:
                log.warning("printer %s: Aurora's timelapse of %s not made: %s", pid, cap["key"], e)
                cap["made"] = {"error": str(e)[:300], "at": time.time()}
                prt_tlcap._save(d, cap)
                continue
            meta = {"name": (h or {}).get("name") or cap.get("file") or "", "begin": (h or {}).get("begin")
                    or int(cap["began"]), "end": (h or {}).get("end") or int(cap["ended"]),
                    "result": (h or {}).get("result"), "duration_s": info["seconds"], "aurora": info}
            m = folder / f"{name}_aurora.json"
            m.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
            os.chmod(m, 0o664)
            cap["made"] = {"video": f"{name}_aurora.mp4", "at": time.time(), **info}
            prt_tlcap._save(d, cap)
            for f in d.glob("f*.jpg"):                 # the video keeps them; the hold frame stays for the page
                if f.name != f"f{(info.get('hold') or 0):05d}.jpg":
                    f.unlink(missing_ok=True)
            made += 1
            log.info("printer %s: Aurora's timelapse %s made (%s frames, %s fps)", pid, name, info["frames"], info["fps"])
    finally:
        _one.release()
    return made
