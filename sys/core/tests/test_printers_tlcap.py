# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1027: Aurora's own frames of a print (prt_tlcap) and her own timelapse (prt_tlmake). The printer's camera and
state are stand-ins here (no printer): frames kept mostly near the end and at the change from printing, a capture
that survives a restart, the frames per second chosen so the video lasts 5–30 s, a hold of about 2 s on the frame
taken once the print was over, the printer's file never touched, Aurora's beside it and listed."""
import io
import json
import shutil
import subprocess
import time

import pytest
from PIL import Image

FF = shutil.which("ffmpeg") and shutil.which("ffprobe")


def jpeg(k: int) -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (320, 240), (k * 7 % 255, 90, 160)).save(b, "JPEG")
    return b.getvalue()


@pytest.fixture
def mods(cfg):
    global prt_actions, prt_camera, prt_store, prt_timelapse, prt_tlcap, prt_tlmake
    from aurora import prt_actions, prt_camera, prt_store, prt_timelapse, prt_tlcap, prt_tlmake  # noqa: F811


@pytest.fixture
def printer(mods, tmp_path, monkeypatch):
    shots = []
    monkeypatch.setattr(prt_store, "get", lambda cfg, user, pid: {"id": pid, "name": "P"} if pid == "p1" else None)
    monkeypatch.setattr(prt_store, "mine", lambda cfg, user: [{"id": "p1", "name": "P"}])

    def folder(cfg, user, pid, make=False):
        if pid != "p1":
            raise prt_actions.NotFound(pid)
        d = tmp_path / ".timelapse" / pid
        if make:
            d.mkdir(parents=True, exist_ok=True)
        return d
    monkeypatch.setattr(prt_timelapse, "_folder", folder)
    monkeypatch.setattr(prt_camera, "frame", lambda cfg, user, pid: (shots.append(pid), jpeg(len(shots)))[1])
    monkeypatch.setattr(prt_tlcap, "_follow", lambda cfg, user, pid: shots.append("follow"))
    prt_tlcap._following.clear()
    return {"dir": tmp_path / ".timelapse" / "p1", "shots": shots}


def st(state, progress, layer, layers=51, file="part.gcode"):
    return {"state": state, "progress": progress, "layer": layer, "layers": layers, "file": file}


def test_frames_mostly_at_the_end_and_after_the_print(printer, monkeypatch):
    monkeypatch.setattr(prt_tlcap, "MID_GAP_S", 0.0)
    monkeypatch.setattr(prt_tlcap, "FOLLOW_S", 0.0)
    prt_tlcap.observe(None, "boss", "p1", st("printing", 10, 5))
    prt_tlcap.observe(None, "boss", "p1", st("printing", 12, 5))          # same layer: no second frame
    prt_tlcap.observe(None, "boss", "p1", st("printing", 50, 25))
    prt_tlcap.observe(None, "boss", "p1", st("printing", 98, 50))         # near the end: the follower is asked
    assert "follow" in printer["shots"]
    for _ in range(prt_tlcap.AFTER):                                       # the follower's reads after the end
        prt_tlcap.observe(None, "boss", "p1", st("idle", 100, 51), follower=True)
    (d, cap), = prt_tlcap.captures(None, "boss", "p1")
    assert cap["ended"] and cap["file"] == "part.gcode"
    assert [f["layer"] for f in cap["frames"]] == [5, 25, 50, 51, 51, 51, 51]
    assert sum(f["after"] for f in cap["frames"]) == prt_tlcap.AFTER
    assert prt_tlmake.hold_frame(cap["frames"])["n"] == 4                # the first after the end
    assert oct((d / "f00001.jpg").stat().st_mode & 0o777) == "0o664"


def test_a_restart_carries_on_and_a_print_ended_meanwhile_is_closed(printer, monkeypatch):
    monkeypatch.setattr(prt_tlcap, "MID_GAP_S", 0.0)
    monkeypatch.setattr(prt_tlcap, "FOLLOW_S", 0.0)
    prt_tlcap.observe(None, "boss", "p1", st("printing", 40, 20))
    prt_tlcap._following.clear()                                           # the process restarted: only the disk
    prt_tlcap.observe(None, "boss", "p1", st("printing", 60, 30))
    assert len(prt_tlcap.captures(None, "boss", "p1")) == 1                # the same capture, carried on
    prt_tlcap.observe(None, "boss", "p1", st("idle", 0, 0, file=""))       # Aurora was off at the end
    (_, cap), = prt_tlcap.captures(None, "boss", "p1")
    assert cap["ended"] and len(cap["frames"]) == 3 and cap["frames"][-1]["after"]


def test_the_frames_per_second_keep_the_video_between_5_and_30_seconds(mods):
    assert prt_tlmake.fps_for(51) == pytest.approx(10.2)                  # 51 layers: 5 s, not 1.7 s
    assert 5 <= 51 / prt_tlmake.fps_for(51) <= 30
    assert 150 / prt_tlmake.fps_for(150) == pytest.approx(5.0)
    assert 3000 / prt_tlmake.fps_for(3000) <= 60                         # capped at MOST_FPS; make() thins to 30 s
    assert prt_tlmake.fps_for(3) == pytest.approx(0.6)


@pytest.mark.skipif(not FF, reason="ffmpeg not installed")
def test_aurora_makes_her_video_beside_the_printers_and_it_is_listed(printer, monkeypatch):
    monkeypatch.setattr(prt_tlcap, "MID_GAP_S", 0.0)
    monkeypatch.setattr(prt_tlcap, "FOLLOW_S", 0.0)
    for k in range(1, 40):
        prt_tlcap.observe(None, "boss", "p1", st("printing", min(99, k * 2.5), k))
    for _ in range(prt_tlcap.AFTER):
        prt_tlcap.observe(None, "boss", "p1", st("idle", 100, 51), follower=True)
    d = printer["dir"]
    printer_copy = d / "T1.mp4"                                            # the printer's own, already copied
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=red:s=320x240:d=1.7:r=30",
                    "-pix_fmt", "yuv420p", str(printer_copy)], check=True, timeout=60)
    before = printer_copy.read_bytes()

    class Drv:
        def status(self):
            return {"state": "idle"}

        def history(self):
            return [{"task": "T1", "name": "part.gcode", "begin": 100, "end": 200, "result": 1, "video": "video/x.mp4"},
                    {"task": "T0", "name": "other.gcode", "begin": 50, "end": 60, "result": 1, "video": ""}]
    monkeypatch.setattr(prt_actions, "driver", lambda cfg, user, pid: Drv())
    monkeypatch.setattr(prt_timelapse, "fetch", lambda cfg, user, pid, task: {"fetched": False})
    assert prt_tlmake.settle(None, "boss", "p1") == 1
    assert prt_tlmake.settle(None, "boss", "p1") == 0                     # made once
    out = d / "T1_aurora.mp4"
    assert out.is_file() and printer_copy.read_bytes() == before            # the printer's file as it was
    (cd, cap), = prt_tlcap.captures(None, "boss", "p1")
    assert cap["task"] == "T1" and cap["made"]["printer_video"]
    assert sorted(p.name for p in cd.glob("f*.jpg")) == [f"f{cap['made']['hold']:05d}.jpg"]   # only the hold kept
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                str(out)], capture_output=True, text=True, timeout=60).stdout)
    assert 5.0 <= dur <= 32.0, dur
    assert cap["made"]["seconds"] >= 5.0
    meta = json.loads((d / "T1_aurora.json").read_text())
    assert meta["name"] == "part.gcode"
    here = prt_timelapse._here(d)
    assert here["T1"]["aurora"] and here["T1"]["printer_copy"]
    item = prt_timelapse._item({"task": "T1", "video": "video/x.mp4"}, here)
    assert item["aurora"] and item["here"]
    assert prt_timelapse.video(None, "boss", "p1", "T1_aurora") == out


@pytest.mark.skipif(not FF, reason="ffmpeg not installed")
def test_without_the_printers_history_aurora_waits_then_makes_hers_alone(printer, monkeypatch):
    prt_tlcap.observe(None, "boss", "p1", st("printing", 98, 50))
    prt_tlcap.observe(None, "boss", "p1", st("idle", 100, 51))
    monkeypatch.setattr(prt_actions, "driver", lambda cfg, user, pid: (_ for _ in ()).throw(OSError("away")))
    assert prt_tlmake.settle(None, "boss", "p1") == 0                     # the printer may still name it
    (d, cap), = prt_tlcap.captures(None, "boss", "p1")
    cap["ended"] = time.time() - prt_tlmake.WAIT_PRINTER_S - 1
    prt_tlcap._save(d, cap)
    assert prt_tlmake.settle(None, "boss", "p1") == 1
    assert (printer["dir"] / f"{cap['key']}_aurora.mp4").is_file()
