# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Run by test_printers_api.py in its own process (the API keeps state in its modules): two users, `boss` (the admin)
and `guest`, and the fake printer on 127.0.0.1. boss saves a printer and a spool, reads its state, asks a print
(approved by boss), pauses, resumes, stops; guest tries every route on boss's ids. Prints one JSON line."""
import json
import socket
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

CODE = "code-of-boss-7781"
fake = FakePrinter(code=CODE, tick=10.0).start()
prt_net.LOOPBACK_FOR_TESTS = True                            # the fake printer only: 127.0.0.1
prt_driver.PORTS["lan_mqtt"] = dict(fake.ports)
tok = {n: core.devices.register(f"{n} phone", "ua", user=n)[0] for n in ("boss", "guest")}
client = TestClient(svc_api.app)
H = {n: {"Authorization": f"Bearer {t}"} for n, t in tok.items()}
bodies: list[str] = []
out: dict = {}


def call(who, method, path, body=None):
    r = client.request(method, path, headers=H[who], json=body)
    bodies.append(r.text)
    return r


def wait(cond, s=5.0):
    end = time.time() + s
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


t0 = time.time()
r = call("boss", "POST", "/v1/aurora/printers", {"name": "Officina", "driver": "lan_mqtt", "address": "127.0.0.1",
                                                  "code": CODE})
out["add"] = r.status_code
out["save_s"] = round(time.time() - t0, 3)
p = r.json()["printer"]
pid = p["id"]
out["reach"] = p["reach"]["ok"] and p["reach"]["auth"] == "ok"
out["serial_filled"] = p["serial"] == fake.serial
out["code_state"] = p["code"]
out["public_refused"] = call("boss", "POST", "/v1/aurora/printers", {"name": "X", "driver": "lan_mqtt",
                                                                      "address": "8.8.8.8"}).status_code
out["status"] = call("boss", "GET", f"/v1/aurora/printers/{pid}/status").json()["status"]["state"]
out["files"] = [f["name"] for f in call("boss", "GET", f"/v1/aurora/printers/{pid}/files").json()["files"]]
r = call("boss", "POST", f"/v1/aurora/printers/{pid}/start", {"file": "benchy.gcode", "slot_map": [{"t": 0, "tray_id": 1}]})
out["start"] = r.status_code
aid = r.json()["approval"]
time.sleep(0.5)
out["sent_before_approval"] = fake.methods.count(1020)
out["guest_approve"] = call("guest", "POST", f"/v1/aurora/approvals/{aid}/approve").status_code
# C1026: a long run holds the run lock (a self-repair on the local model): the approved print starts all the same
core._run_lock.acquire()
try:
    r = call("boss", "POST", f"/v1/aurora/approvals/{aid}/approve")
    out["approve"], out["approve_queued"] = r.status_code, r.json().get("queued")
    wait(lambda: fake.methods.count(1020) >= 1)
    time.sleep(0.3)
    out["sent_after_approval"] = fake.methods.count(1020)            # while the lock is still held
    run = core._runs.get(r.json().get("run_id"), {})
    wait(lambda: run.get("done"))
    out["approval_run"] = [run.get("origin"), bool(run.get("done")),
                           [e["event"] for e in run.get("events", []) if e["event"].startswith("approval.")]]
    # a kind that still waits for the lock: said «in coda» until it runs
    from aurora.sys_approvals import Approvals  # noqa: E402
    from aurora import sys_context  # noqa: E402
    with sys_context.acting_as("boss"):
        qid = Approvals(core.cfg).request("project_size", "internal", "grow", "a test", {}, {"project": "nothing"})["id"]
    r = call("boss", "POST", f"/v1/aurora/approvals/{qid}/approve")
    q = [a for a in call("boss", "GET", "/v1/aurora/approvals").json() if a["id"] == qid][0]
    out["queued"] = [r.json().get("queued"), q["status"], q.get("queued")]
finally:
    core._run_lock.release()
wait(lambda: [a for a in call("boss", "GET", "/v1/aurora/approvals").json() if a["id"] == qid][0]["status"] != "approved")
q = [a for a in call("boss", "GET", "/v1/aurora/approvals").json() if a["id"] == qid][0]
out["queued_after"] = [q["status"] in ("executed", "failed"), q.get("queued")]
wait(lambda: call("boss", "GET", f"/v1/aurora/printers/{pid}/status").json()["status"]["state"] == "printing")
out["after_start"] = call("boss", "GET", f"/v1/aurora/printers/{pid}/status").json()["status"]["state"]
s = call("boss", "POST", "/v1/aurora/spools", {"material": "PETG", "colour": "red", "hex": "#ff0000",
                                                "initial_g": 1000, "remaining_g": 900, "slot": 1, "printer": pid})
out["spool"] = s.status_code
sid = s.json()["spool"]["id"]

ids = {"pid": pid, "sid": sid}
guest = {}
for name, (m, path, body) in {
        "status": ("GET", f"/v1/aurora/printers/{pid}/status", None),
        "files": ("GET", f"/v1/aurora/printers/{pid}/files", None),
        "check": ("POST", f"/v1/aurora/printers/{pid}/check", None),
        "start": ("POST", f"/v1/aurora/printers/{pid}/start", {"file": "benchy.gcode"}),
        "pause": ("POST", f"/v1/aurora/printers/{pid}/pause", None),
        "resume": ("POST", f"/v1/aurora/printers/{pid}/resume", None),
        "stop": ("POST", f"/v1/aurora/printers/{pid}/stop", None),
        "put": ("PUT", f"/v1/aurora/printers/{pid}", {"name": "mine now"}),
        "delete": ("DELETE", f"/v1/aurora/printers/{pid}", None),
        "spool_put": ("PUT", f"/v1/aurora/spools/{sid}", {"material": "x"}),
        "spool_delete": ("DELETE", f"/v1/aurora/spools/{sid}", None)}.items():
    guest[name] = call("guest", m, path, body).status_code
out["guest"] = guest
out["guest_lists"] = [call("guest", "GET", "/v1/aurora/printers").json()["printers"],
                      call("guest", "GET", "/v1/aurora/spools").json()["spools"]]
out["guest_all"] = call("guest", "GET", "/v1/aurora/printers/all").status_code
everyone = call("boss", "GET", "/v1/aurora/printers/all").json()
out["all"] = {"users": sorted({r["user"] for r in everyone["printers"]}), "spools": everyone["spools"]}

out["pause"] = call("boss", "POST", f"/v1/aurora/printers/{pid}/pause").status_code
wait(lambda: call("boss", "GET", f"/v1/aurora/printers/{pid}/status").json()["status"]["state"] == "paused")
out["paused"] = call("boss", "GET", f"/v1/aurora/printers/{pid}/status").json()["status"]["state"]
out["resume"] = call("boss", "POST", f"/v1/aurora/printers/{pid}/resume").status_code
wait(lambda: call("boss", "GET", f"/v1/aurora/printers/{pid}/status").json()["status"]["state"] == "printing")
out["stop"] = call("boss", "POST", f"/v1/aurora/printers/{pid}/stop").status_code
wait(lambda: call("boss", "GET", f"/v1/aurora/printers/{pid}/status").json()["status"]["state"] == "idle")
out["stopped"] = call("boss", "GET", f"/v1/aurora/printers/{pid}/status").json()["status"]["state"]
# owner, 20 Dec: «🔄 Leggi dalla stampante» — the unit's slots read, the spools updated; another user's printer: 404
fake.canvas = {"active_canvas_id": 0, "active_tray_id": 0, "canvas_list": [{"canvas_id": 0, "connected": 1, "tray_list": [
    {"tray_id": 0, "filament_type": "PETG", "filament_color": "#00AA00", "status": 1},
    {"tray_id": 1, "filament_type": "?", "filament_color": "", "status": 0}]}]}
r = call("boss", "POST", "/v1/aurora/spools/sync", {})
out["sync"] = [r.status_code] + [[q["ok"], len(q["slots"] or []), len(q["spools"]["created"])] for q in r.json()["printers"]]
out["sync_guest"] = call("guest", "POST", "/v1/aurora/spools/sync", {"printer": pid}).status_code
r = call("boss", "GET", "/v1/aurora/spools/usage")
out["usage"] = [r.status_code, type(r.json()["prints"]).__name__]
out["using"] = call("boss", "GET", f"/v1/aurora/printers/{pid}/status").json().get("using")

# a printer this server cannot reach (the cloud case): saved and marked, nothing sent
with socket.socket() as sk:
    sk.bind(("127.0.0.1", 0))
    dead = sk.getsockname()[1]
prt_driver.PORTS["lan_mqtt"] = {"mqtt": dead, "discovery": dead, "http": dead, "camera": dead}
before = len(fake.methods)
t0 = time.time()
# C898: a user's printer only on an address the admin approved — refused first, then approved on the admin's route
out["guest_unapproved"] = call("guest", "POST", "/v1/aurora/printers", {"name": "Casa mia", "driver": "lan_mqtt",
                                                                       "address": "127.0.0.1"}).status_code
out["guest_cannot_approve"] = call("guest", "PUT", "/v1/aurora/printers/allowed", {"addresses": ["127.0.0.1"]}).status_code
out["approved"] = call("boss", "PUT", "/v1/aurora/printers/allowed", {"addresses": ["127.0.0.1"]}).json()
r = call("guest", "POST", "/v1/aurora/printers", {"name": "Casa mia", "driver": "lan_mqtt", "address": "127.0.0.1",
                                                   "code": "123456"})
out["unreach_s"] = round(time.time() - t0, 3)
g = r.json()["printer"]
out["unreach"] = {"saved": r.status_code, "ok": g["reach"]["ok"], "relay": g["reach"]["relay"], "code": g["code"]}
out["unreach_status"] = call("guest", "GET", f"/v1/aurora/printers/{g['id']}/status").status_code
out["unreach_sent"] = len(fake.methods) - before
prt_driver.close_all()
fake.stop()

logs = "".join(p.read_text(errors="replace") for p in root.rglob("*") if p.is_file() and p.suffix in (".log", ".jsonl"))
out["code_in_bodies"] = sum(CODE in b for b in bodies)
out["code_in_logs"] = logs.count(CODE)
plain = [str(p.relative_to(root)) for p in root.rglob("*") if p.is_file() and CODE.encode() in p.read_bytes()]
out["code_in_files"] = plain
print(json.dumps(out))
