# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Run by test_printers_slicer_api.py in its own process (the API keeps state in its modules): N180 C through the
API. Root «installed» 2.5.3 (a record read as root's), the release page says 2.6.0 (a stand-in network), the trial
copy and the slicers are stand-ins. `boss` (admin) runs the check, sees the trial and approves the switch; `guest`
sees only which version prints and may neither check nor approve. Prints one JSON line."""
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
from aurora import prt_profiles, prt_release, prt_slice, prt_update  # noqa: E402
from aurora.api import core  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from slicer_fakes import Flatpak, Net, site, vendor_files  # noqa: E402

src = root / "src"
for rel, b in vendor_files().items():
    (src / rel).parent.mkdir(parents=True, exist_ok=True)
    (src / rel).write_bytes(b)
prt_profiles.build(src / prt_release.VENDOR, prt_release.PRINTERS["cc2"], root / "root-presets")
rec = {"active": "2.5.3", "versions": {"2.5.3": {"profiles": str(root / "root-presets"), "notes": "https://github.com/n"}}}
prt_slice.system = lambda record=None: rec
prt_slice.available = lambda c, refresh=False: {"ok": True, "why": "", "account": "aurora", "version": rec["active"]}
fake = str(base["AURORA_SLICER_CMD"])                    # «the current version»: the .env's stand-in
prt_update.TRIAL_CMD = fake + " --scale 1.01"
prt_update.runtime = lambda c: root / "runtime"
net, flat = Net(site("2.6.0")), Flatpak()
prt_release.get = net                                    # the defaults of check() were bound at import: patch them
prt_update.check.__defaults__ = (net, flat, None, None, None, True)

tok = {n: core.devices.register(f"{n} phone", "ua", user=n)[0] for n in ("boss", "guest")}
client = TestClient(svc_api.app)
H = {n: {"Authorization": f"Bearer {t}"} for n, t in tok.items()}
out: dict = {}


def call(who, method, path, body=None, **kw):
    return client.request(method, path, headers=H[who], json=body, **kw)


out["guest_view"] = sorted(call("guest", "GET", "/v1/aurora/printers/slicer").json())
out["boss_before"] = call("boss", "GET", "/v1/aurora/printers/slicer").json()["active"]
out["guest_check"] = call("guest", "POST", "/v1/aurora/printers/slicer/check").status_code
out["check"] = call("boss", "POST", "/v1/aurora/printers/slicer/check").json()
end = time.monotonic() + 60
while time.monotonic() < end and any(t.is_alive() for t in __import__("aurora.api.printers", fromlist=["x"])._slicer_check):
    time.sleep(0.1)
s = call("boss", "GET", "/v1/aurora/printers/slicer").json()
out["verdict"] = s["candidate"].get("verdict")
out["why"] = s["candidate"].get("why")
aid = s["candidate"].get("approval")
out["guest_approve"] = call("guest", "POST", f"/v1/aurora/approvals/{aid}/approve").status_code
out["approve"] = call("boss", "POST", f"/v1/aurora/approvals/{aid}/approve").status_code
end = time.monotonic() + 30
cards = []
while time.monotonic() < end and not any(c["id"] == "slicer" for c in cards):
    cards = call("boss", "GET", "/v1/aurora/commands").json()["cards"]
    time.sleep(0.2)
out["card"] = next((c["command"] for c in cards if c["id"] == "slicer"), None)
out["if_due"] = call("boss", "POST", "/v1/aurora/printers/slicer/check", params={"if_due": "true"}).json()
out["switched"] = rec["active"]
out["installs"] = [c for c in flat.calls if c[:2] == ["flatpak", "install"]]
print(json.dumps(out))
