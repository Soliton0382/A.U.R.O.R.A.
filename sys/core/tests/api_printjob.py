# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Run by test_printers_job_api.py in its own process (the API keeps state in its modules): N180 phase B through the
API. `boss` has a project with a two-part model, a printer (the fake one on 127.0.0.1) and two spools loaded in slots
1 and 3; the job is sliced (the stand-in slicer named in the .env), downloaded for a USB stick, sent, and started only
when boss approves the card. `guest` tries boss's job. Prints one JSON line."""
import io
import json
import sys
import time
import zipfile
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
from aurora import prt_driver, prt_net, sys_context  # noqa: E402
from aurora.api import core  # noqa: E402
from fake_printer import FakePrinter  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from test_prj_print import _box  # noqa: E402

with sys_context.acting_as("boss"):
    m = C.get().path("AURORA_PROJECTS_DIR") / "braccio" / "cad" / "v1"
m.mkdir(parents=True)
(m / "parts.json").write_text(json.dumps({"parts": [{"sign": 10, "name": "Base", "size_mm": [40, 40, 8]},
                                                    {"sign": 20, "name": "Leva", "size_mm": [60, 10, 10]}]}))
(m / "part_0.stl").write_text(_box("a", 40, 40, 8))
(m / "part_1.stl").write_text(_box("b", 60, 10, 10))

CODE = "code-of-boss-4410"
fake = FakePrinter(code=CODE, tick=10.0).start()
prt_net.LOOPBACK_FOR_TESTS = True
prt_driver.PORTS["lan_mqtt"] = dict(fake.ports)
tok = {n: core.devices.register(f"{n} phone", "ua", user=n)[0] for n in ("boss", "guest")}
client = TestClient(svc_api.app)
H = {n: {"Authorization": f"Bearer {t}"} for n, t in tok.items()}
out: dict = {}


def call(who, method, path, body=None):
    return client.request(method, path, headers=H[who], json=body)


pid = call("boss", "POST", "/v1/aurora/printers", {"name": "Officina", "driver": "lan_mqtt", "address": "127.0.0.1",
                                                   "code": CODE}).json()["printer"]["id"]
sp = [call("boss", "POST", "/v1/aurora/spools", {"material": "PLA", "colour": c, "profile": "Test PLA", "slot": s,
                                                 "printer": pid}).json()["spool"]["id"] for c, s in (("viola", 1), ("nero", 3))]
opts = call("boss", "GET", "/v1/aurora/projects/braccio/cad/v1/job").json()
out["options"] = {"parts": [p["sign"] for p in opts["parts"]], "slicer": opts["slicer"]["ok"],
                  "nozzles": sorted(opts["presets"]), "roles": sorted(opts["roles"]),
                  "printers": [p["reachable"] for p in opts["printers"]], "spools": len(opts["spools"])}
out["guest_options"] = call("guest", "GET", "/v1/aurora/projects/braccio/cad/v1/job").status_code
r = call("boss", "POST", "/v1/aurora/projects/braccio/cad/v1/job",
         {"nozzle": "0.4", "process": "Std 0.4", "parts": [{"sign": 10, "spool": sp[0], "role": "estetica"},
                                                          {"sign": 20, "spool": sp[1], "role": "urti"}]})
out["make"] = r.status_code
job = r.json()["job"]
out["filaments"] = [f["t"] for f in job["filaments"]]
out["guest_spool"] = call("guest", "POST", "/v1/aurora/projects/braccio/cad/v1/job",
                          {"nozzle": "0.4", "process": "Std 0.4", "parts": [{"sign": 10, "spool": sp[0]}]}).status_code
z = call("boss", "GET", f"/v1/aurora/projects/braccio/jobs/{job['id']}/usb.zip?lang=it")
out["usb"] = [z.status_code, sorted(zipfile.ZipFile(io.BytesIO(z.content)).namelist())]
out["guest_usb"] = call("guest", "GET", f"/v1/aurora/projects/braccio/jobs/{job['id']}/usb.zip").status_code
out["guest_send"] = call("guest", "POST", f"/v1/aurora/projects/braccio/jobs/{job['id']}/send",
                         {"printer": pid}).status_code
s = call("boss", "POST", f"/v1/aurora/projects/braccio/jobs/{job['id']}/send", {"printer": pid})
out["send"] = s.status_code
aid = s.json()["approval"]
time.sleep(0.5)
out["on_printer"] = job["file"] in fake.files
out["before"] = fake.methods.count(1020)
card = next(a for a in call("boss", "GET", "/v1/aurora/approvals").json() if a["id"] == aid)
out["card"] = {"parts": [p["name"] for p in card["preview"]["job"]["parts"]],
               "grams": card["preview"]["job"]["weight_g"] == job["stats"]["weight_g"]}
out["guest_approve"] = call("guest", "POST", f"/v1/aurora/approvals/{aid}/approve").status_code
out["approve"] = call("boss", "POST", f"/v1/aurora/approvals/{aid}/approve").status_code
end = time.time() + 5
while time.time() < end and fake.methods.count(1020) < 1:
    time.sleep(0.05)
out["after"] = fake.methods.count(1020)
out["slot_map"] = (getattr(fake, "last_start", None) or {}).get("config", {}).get("slot_map")
prt_driver.close_all()
fake.stop()
print(json.dumps(out))
