# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Run by test_printers_library_api.py in its own process (the API keeps state in its modules): N180 §13 D1/D3
through the API. `boss` puts a model (an invented box) in his folder with its licence, a file dropped by hand is
told by the round's scan, the model is sliced (the stand-in slicer) and sent to the fake printer on 127.0.0.1: an
approval card, nothing started. `guest` sees none of it. Prints one JSON line."""
import json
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
from test_prj_print import _box  # noqa: E402

CODE = "code-of-boss-6620"
fake = FakePrinter(code=CODE, tick=10.0).start()
prt_net.LOOPBACK_FOR_TESTS = True
prt_driver.PORTS["lan_mqtt"] = dict(fake.ports)
tok = {n: core.devices.register(f"{n} phone", "ua", user=n)[0] for n in ("boss", "guest")}
client = TestClient(svc_api.app)
H = {n: {"Authorization": f"Bearer {t}"} for n, t in tok.items()}
out: dict = {}


def call(who, method, path, body=None, **kw):
    return client.request(method, path, headers=H[who], json=body, **kw)


def events(name):
    return [a for a in core._activity if a["event"] == name]


r = client.post("/v1/aurora/models3d", params={"name": "gancio.stl", "kind": "cc-by", "author": "Ada",
                                               "source": "https://library.example/m/1"},
                content=_box("g", 30, 10, 5).encode(), headers={**H["boss"], "Content-Type": "application/octet-stream"})
out["put"] = r.status_code
mid = r.json()["model"]["id"]
out["told_put"] = [e["payload"]["name"] for e in events("printer.model")]
out["told_user"] = sorted({e["user"] for e in events("printer.model")})
lst = call("boss", "GET", "/v1/aurora/models3d").json()
out["list"] = [(m["name"], m["licence"]["kind"]) for m in lst["models"]]
out["folder"] = (root / "usr" / "boss" / "3d_models" / ".aurora-nobackup").is_file()
out["guest_list"] = [m["name"] for m in call("guest", "GET", "/v1/aurora/models3d").json()["models"]]
out["guest_licence"] = call("guest", "PUT", f"/v1/aurora/models3d/{mid}/licence", {"kind": "cc0"}).status_code
out["guest_job"] = call("guest", "POST", f"/v1/aurora/models3d/{mid}/job", {"nozzle": "0.4"}).status_code
out["guest_scan"] = call("guest", "POST", "/v1/aurora/models3d/scan").status_code
out["bad_name"] = client.post("/v1/aurora/models3d", params={"name": "../x.stl"}, content=b"solid",
                              headers={**H["boss"], "Content-Type": "application/octet-stream"}).status_code
pa = call("boss", "GET", f"/v1/aurora/models3d/{mid}/paint")                # C1036: the recoloured preview
out["paint"] = [pa.status_code, pa.json().get("used")]
pc = call("boss", "GET", f"/v1/aurora/models3d/{mid}/colours.png", params={"c": "FF0000"})
out["colours_png"] = [pc.status_code, pc.headers.get("content-type"), pc.content[:4] == b"\x89PNG"]
out["colours_bad"] = call("boss", "GET", f"/v1/aurora/models3d/{mid}/colours.png", params={"c": "red"}).status_code
out["guest_colours"] = call("guest", "GET", f"/v1/aurora/models3d/{mid}/colours.png").status_code
(root / "usr" / "boss" / "3d_models" / "a-mano.stl").write_text(_box("h", 5, 5, 5))
out["scan"] = call("boss", "POST", "/v1/aurora/models3d/scan").json()
out["scan_again"] = call("boss", "POST", "/v1/aurora/models3d/scan").json()
pid = call("boss", "POST", "/v1/aurora/printers", {"name": "Officina", "driver": "lan_mqtt", "address": "127.0.0.1",
                                                   "code": CODE}).json()["printer"]["id"]
sp = call("boss", "POST", "/v1/aurora/spools", {"material": "PLA", "colour": "blu", "profile": "Test PLA", "slot": 4,
                                                "printer": pid}).json()["spool"]["id"]
j = call("boss", "POST", f"/v1/aurora/models3d/{mid}/job", {"nozzle": "0.4", "process": "Std 0.4", "spools": [sp]})
out["job"] = j.status_code
job = j.json()["job"]
out["guest_send"] = call("guest", "POST", f"/v1/aurora/models3d/jobs/{job['id']}/send", {"printer": pid}).status_code
s = call("boss", "POST", f"/v1/aurora/models3d/jobs/{job['id']}/send", {"printer": pid})
out["send"] = s.status_code
time.sleep(0.3)
out["started"] = fake.methods.count(1020)
card = next(a for a in call("boss", "GET", "/v1/aurora/approvals").json() if a["id"] == s.json()["approval"])
out["card"] = {"status": card["status"], "licence": "Ada" in card["preview"]["job"]["licence"]}
prt_driver.close_all()
fake.stop()
print(json.dumps(out))
