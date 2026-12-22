# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Run by test_printers_timelapse.py in its own process (the API keeps state in its modules): N180 D4-lite through
the API — `boss` (the admin) with the fake printer on 127.0.0.1 sees its camera's frames and its timelapses; `guest`
tries every route on boss's ids. Prints one JSON line."""
import json
import os
import stat
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent / "script"))
sys.path.insert(0, str(HERE))

from aurora import sys_config as C  # noqa: E402

root = Path(sys.argv[1])
base = C.load(root / ".env", check_root=False)
base.path("AURORA_STATUS_DIR").mkdir(parents=True, exist_ok=True)
(base.path("AURORA_STATUS_DIR") / "users_layout.json").write_text(json.dumps({"layout": 1, "admin": "boss"}))
from aurora.sys_users import Users  # noqa: E402
from aurora import sys_users_layout as L  # noqa: E402

users = Users(base)
users.add("boss", "admin", "a long password")
users.add("guest", "user", "another long password")
for n in ("boss", "guest"):
    L.make_home(base, n)
C._cached = C._view(base)

import svc_api  # noqa: E402
from aurora import prt_driver, prt_net  # noqa: E402
from aurora.api import core  # noqa: E402
from fake_printer import FakePrinter  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

CODE = "code-of-boss-5519"
TASK = "0f1e2d3c-aaaa-bbbb-cccc-000000000001"
RAW = "0f1e2d3c-aaaa-bbbb-cccc-000000000002"
MP4 = b"\x00\x00\x00\x18ftypmp42" + os.urandom(3 * 1024 * 1024)        # a few MiB: more than one read
fake = FakePrinter(code=CODE, tick=10.0).start()
fake.history = [
    {"task_id": TASK, "task_name": "bracket.gcode", "begin_time": 1766200000, "end_time": 1766203600, "task_status": 1,
     "time_lapse_video_status": 2, "time_lapse_video_url": "video/bracket1766200000.mp4",
     "time_lapse_video_size": len(MP4), "time_lapse_video_duration": 12},
    {"task_id": RAW, "task_name": "clip.gcode", "begin_time": 1766100000, "end_time": 1766100900, "task_status": 1,
     "time_lapse_video_status": 1, "time_lapse_video_url": "picture/clip1766100000"},
    {"task_id": "no-video", "task_name": "plain.gcode", "begin_time": 1766000000, "task_status": 1,
     "time_lapse_video_status": 0, "time_lapse_video_url": ""}]
fake.stored["video/bracket1766200000.mp4"] = MP4
prt_net.LOOPBACK_FOR_TESTS = True                            # the fake printer only: 127.0.0.1
prt_driver.PORTS["lan_mqtt"] = dict(fake.ports)
tok = {n: core.devices.register(f"{n} phone", "ua", user=n)[0] for n in ("boss", "guest")}
client = TestClient(svc_api.app)
H = {n: {"Authorization": f"Bearer {t}"} for n, t in tok.items()}
bodies: list[bytes] = []
out: dict = {}


def call(who, method, path, body=None):
    r = client.request(method, path, headers=H[who], json=body)
    bodies.append(r.content)
    return r


pid = call("boss", "POST", "/v1/aurora/printers", {"name": "Officina", "driver": "lan_mqtt", "address": "127.0.0.1",
                                                    "code": CODE}).json()["printer"]["id"]
P = f"/v1/aurora/printers/{pid}"
out["frame_off"] = call("boss", "GET", f"{P}/frame").status_code
r = call("boss", "POST", f"{P}/camera")
out["camera_on"] = [r.status_code, r.json()]
r = call("boss", "GET", f"{P}/frame")
out["frame"] = [r.status_code, r.headers.get("content-type"), r.content[:2] == b"\xff\xd8"]
t0 = time.time()
for _ in range(5):                                           # five pages at once: one read of the printer
    call("boss", "GET", f"{P}/frame")
out["frames_fast_s"] = round(time.time() - t0, 3)

# the live view: one connection to the printer for every viewer, at most MOST_FPS frames a second, closed after
from aurora import prt_stream  # noqa: E402
prt_stream.LINGER_S = 1.0
fake.cam_frames, fake.cam_gap = 100000, 0.01                 # the printer's stream: ~100 frames a second
out["guest_stream"] = call("guest", "GET", f"{P}/stream").status_code
import httpx  # noqa: E402
import socket as _socket  # noqa: E402
import threading  # noqa: E402
import uvicorn  # noqa: E402
_s = _socket.socket()
_s.bind(("127.0.0.1", 0))
_port = _s.getsockname()[1]
_s.close()
srv = uvicorn.Server(uvicorn.Config(svc_api.app, host="127.0.0.1", port=_port, log_level="error"))
threading.Thread(target=srv.run, daemon=True).start()      # a real server: the test client waits for a whole body
while not srv.started:
    time.sleep(0.05)
U = f"http://127.0.0.1:{_port}"
with httpx.stream("GET", f"{U}{P}/stream", headers=H["boss"], timeout=10) as r1, \
        httpx.stream("GET", f"{U}{P}/stream", headers=H["boss"], timeout=10) as r2:
    out["stream_type"] = r1.headers.get("content-type")
    got, t0 = b"", time.time()
    for chunk in r1.iter_bytes():
        got += chunk
        if got.count(b"--frame") >= 16:
            break
    out["stream_s"] = round(time.time() - t0, 3)
    two = next(r2.iter_bytes())
    out["stream_parts"] = [got.count(b"\xff\xd8"), two.startswith(b"--frame")]
    out["stream_connections"] = fake.cam_connections        # two viewers, one connection
    r = call("boss", "GET", f"{P}/frame")                    # the still frame from the live one: no new connection
    out["frame_while_live"] = [r.status_code, fake.cam_connections]
t0 = time.time()
while fake.cam_connections and time.time() - t0 < 10:
    time.sleep(0.1)
out["stream_closed_s"] = round(time.time() - t0, 1) if not fake.cam_connections else None
fake.cam_frames, fake.cam_gap = 2, 0.0
srv.should_exit = True

lst = call("boss", "GET", f"{P}/timelapses").json()
out["list"] = [(i["task"], i["ready"], i["raw"], i["here"]) for i in lst["items"]]
out["list_away"] = lst["away"]
with fake.lock:
    fake._set(machine_status={"status": 2, "sub_status": 2075, "progress": 10})
time.sleep(0.3)
out["fetch_printing"] = call("boss", "POST", f"{P}/timelapses/{TASK}/fetch").status_code
with fake.lock:
    fake._set(machine_status={"status": 1, "sub_status": 2077, "progress": 100})
time.sleep(0.3)
out["video_before"] = call("boss", "GET", f"{P}/timelapses/{TASK}/video").status_code
r = call("boss", "POST", f"{P}/timelapses/{TASK}/fetch")
out["fetch"] = [r.status_code, r.json().get("bytes") == len(MP4)]
out["fetch_again"] = call("boss", "POST", f"{P}/timelapses/{TASK}/fetch").json().get("fetched")
r = call("boss", "GET", f"{P}/timelapses/{TASK}/video")
out["video"] = [r.status_code, r.headers.get("content-type"), r.content == MP4]
r = client.get(f"{P}/timelapses/{TASK}/video", headers={**H["boss"], "Range": "bytes=0-99"})
out["video_range"] = [r.status_code, len(r.content)]
out["unknown"] = call("boss", "POST", f"{P}/timelapses/no-video/fetch").status_code
out["render"] = call("boss", "POST", f"{P}/timelapses/{RAW}/render").status_code
out["after_render"] = [i["ready"] for i in call("boss", "GET", f"{P}/timelapses").json()["items"] if i["task"] == RAW]

folder = L.usr_home(base, "boss") / "3d_models" / ".timelapse" / pid
out["files"] = sorted(p.name for p in folder.iterdir())
out["modes"] = {p.name: oct(stat.S_IMODE(p.stat().st_mode)) for p in folder.iterdir()}
top = L.usr_home(base, "boss")                             # setgid only inherited, never set (C1024)
out["setgid_inherited"] = bool(folder.stat().st_mode & stat.S_ISGID) == bool(top.stat().st_mode & stat.S_ISGID)
out["dir_mode"] = oct(stat.S_IMODE(folder.stat().st_mode) & 0o777)

guest = {}
for name, (m, path) in {"frame": ("GET", f"{P}/frame"), "camera": ("POST", f"{P}/camera"),
                        "list": ("GET", f"{P}/timelapses"), "fetch": ("POST", f"{P}/timelapses/{TASK}/fetch"),
                        "render": ("POST", f"{P}/timelapses/{RAW}/render"),
                        "video": ("GET", f"{P}/timelapses/{TASK}/video")}.items():
    guest[name] = call("guest", m, path).status_code
out["guest"] = guest

# the printer away: the copies already in Aurora are still listed and played
prt_driver.close_all()
fake.stop()
lst = call("boss", "GET", f"{P}/timelapses")
out["away"] = [lst.status_code, [i["task"] for i in lst.json()["items"]], bool(lst.json()["away"])]
out["away_video"] = call("boss", "GET", f"{P}/timelapses/{TASK}/video").status_code
prt_driver.close_all()

addr = (b"127.0.0.1:%d" % fake.ports["camera"], b"127.0.0.1:%d" % fake.ports["http"], b"action=stream")
out["address_in_bodies"] = sum(any(a in b for a in addr) for b in bodies)
out["code_in_bodies"] = sum(CODE.encode() in b for b in bodies)
logs = "".join(p.read_text(errors="replace") for p in root.rglob("*") if p.is_file() and p.suffix in (".log", ".jsonl"))
out["code_in_logs"] = logs.count(CODE)
print(json.dumps(out))
