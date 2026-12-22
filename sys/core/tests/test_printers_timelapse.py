# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N180 §13 D4-lite: the printer's camera and its own timelapses seen in Aurora. The driver against the fake printer
on 127.0.0.1 (the history 1036, the download on the HTTP port with its token, a silent printer, the chunked answer
with a Content-Length too, the render 1051), then the API in its own process (api_printers_live.py): frames and
videos for the owner only, never the printer's address or code in an answer, not while printing, copies kept in
the models folder with plain modes."""
import io
import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from aurora import prt_lanmqtt
from aurora.prt_driver import PrinterError
from fake_printer import FakePrinter

HERE = Path(__file__).resolve().parent
WINDOWS = {k: os.environ[k] for k in ("SYSTEMROOT",) if k in os.environ}
CODE = "4242"


@pytest.fixture
def fake():
    f = FakePrinter(code=CODE).start()
    yield f
    f.stop()


def drv(f, code=CODE):
    return prt_lanmqtt.LanMqtt("127.0.0.1", "", code, dict(f.ports))


def test_history_names_the_videos_and_the_download_needs_the_code(fake):
    fake.history = [{"task_id": "t-1", "task_name": "a.gcode", "begin_time": 5, "time_lapse_video_status": 2,
                     "time_lapse_video_url": "video/a5.mp4", "time_lapse_video_size": 4},
                    {"task_id": "t-2", "task_name": "b.gcode", "time_lapse_video_status": 1,
                     "time_lapse_video_url": "picture/b6"},
                    {"task_id": "t-3", "time_lapse_video_url": "../etc/passwd"}, "not a dict"]
    fake.stored["video/a5.mp4"] = b"MP4!"
    d = drv(fake)
    try:
        h = d.history()
        assert [(x["task"], x["video"], x["frames"]) for x in h] == [("t-1", "video/a5.mp4", ""), ("t-2", "", "picture/b6"),
                                                                     ("t-3", "", "")]
        buf = io.BytesIO()
        assert d.download("video/a5.mp4", buf) == 4 and buf.getvalue() == b"MP4!"
        with pytest.raises(PrinterError):
            drv(fake, "wrong").download("video/a5.mp4", io.BytesIO())         # the token is the access code
        with pytest.raises(PrinterError):
            d.download("video/a5.mp4", io.BytesIO(), limit=2)                 # never more than allowed
        with pytest.raises(PrinterError):
            d.render("video/a5.mp4")                                          # only raw frames are rendered
        assert d.render("picture/b6")["accepted"] and 1051 in fake.methods
        assert [x["video"] for x in d.history() if x["task"] == "t-2"] == ["video/b6.mp4"]
    finally:
        d.close()


def _server(answer):
    """A one-connection HTTP server on 127.0.0.1 that answers with `answer(conn)`; its port."""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(1)

    def run():
        c, _ = s.accept()
        c.recv(65536)
        try:
            answer(c)
        finally:
            time.sleep(0.2)
            c.close()
            s.close()
    threading.Thread(target=run, daemon=True).start()
    return s.getsockname()[1]


def test_a_missing_video_is_silence_and_ends_in_time():
    port = _server(lambda c: time.sleep(2.0))                # the printer accepts, then never answers
    d = prt_lanmqtt.LanMqtt("127.0.0.1", "SN1", CODE, {"http": port})
    t0 = time.time()
    with pytest.raises(PrinterError, match="no answer"):
        d.download("video/x.mp4", io.BytesIO(), head_s=0.5)
    assert time.time() - t0 < 1.5


def test_the_chunked_answer_with_a_length_too_is_read_whole():
    body = b"x" * 3000 + b"END"
    chunks = b"%x\r\n" % 1000 + body[:1000] + b"\r\n" + b"%x\r\n" % 2003 + body[1000:] + b"\r\n0\r\n\r\n"
    head = (b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\nTransfer-Encoding: chunked\r\n"
            b"Content-Disposition: attachment; filename=\"video/x.mp4\"\r\n\r\n" % len(body))
    port = _server(lambda c: c.sendall(head + chunks))
    d = prt_lanmqtt.LanMqtt("127.0.0.1", "SN1", CODE, {"http": port})
    buf = io.BytesIO()
    assert d.download("video/x.mp4", buf) == len(body) and buf.getvalue() == body


def test_camera_and_timelapses_through_the_api(cfg):
    r = subprocess.run([sys.executable, str(HERE / "api_printers_live.py"), str(cfg.root)], capture_output=True,
                       text=True, timeout=240,
                       env={**WINDOWS, "PATH": "/usr/bin:/bin", "AURORA_ENV_FILE": str(cfg.env_file)})
    assert r.returncode == 0, r.stderr[-3000:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["frame_off"] == 502                                    # camera off: said, nothing else
    assert out["camera_on"] == [200, {"on": True}]                    # no URL handed to the page
    assert out["frame"] == [200, "image/jpeg", True]
    # the live view (owner, 20 Dec): another user's printer not found; two viewers on one connection to the printer;
    # at most 15 frames a second (16 frames: about a second); /frame served from it; closed after the last viewer
    assert out["guest_stream"] == 404
    assert out["stream_type"].startswith("multipart/x-mixed-replace")
    assert out["stream_parts"][0] >= 15 and out["stream_parts"][1]
    assert out["stream_s"] >= 0.8, out["stream_s"]
    assert out["stream_connections"] == 1 and out["frame_while_live"] == [200, 1]
    assert out["stream_closed_s"] is not None and out["stream_closed_s"] <= 8
    assert out["list"] == [["0f1e2d3c-aaaa-bbbb-cccc-000000000001", True, False, False],
                           ["0f1e2d3c-aaaa-bbbb-cccc-000000000002", False, True, False]]
    assert out["list_away"] is None
    assert out["fetch_printing"] == 409 and out["video_before"] == 404
    assert out["fetch"] == [200, True] and out["fetch_again"] is False
    assert out["video"] == [200, "video/mp4", True] and out["video_range"] == [206, 100]
    assert out["unknown"] == 404 and out["render"] == 200 and out["after_render"] == [True]
    names = ["0f1e2d3c-aaaa-bbbb-cccc-000000000001.json", "0f1e2d3c-aaaa-bbbb-cccc-000000000001.mp4"]
    assert out["files"] == names and set(out["modes"].values()) == {"0o664"}
    assert out["setgid_inherited"] and out["dir_mode"] == "0o770"
    assert out["guest"] == {k: 404 for k in out["guest"]}, out["guest"]
    assert out["away"] == [200, ["0f1e2d3c-aaaa-bbbb-cccc-000000000001"], True] and out["away_video"] == 200
    assert out["address_in_bodies"] == 0 and out["code_in_bodies"] == 0 and out["code_in_logs"] == 0
    print(json.dumps({k: out[k] for k in ("frames_fast_s", "stream_s", "stream_closed_s")}))
