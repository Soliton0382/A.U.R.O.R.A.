# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Run by test_sleep.py in its own process (the API keeps state in its modules): 😴 Nanna (N183) through the API.
`boss` (admin) reads the state, puts Aurora to sleep and wakes her; `guest` gets 403 on all three. systemctl, the GPUs
and the reasoner are stand-ins: nothing real is started or stopped. Prints one JSON line."""
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent / "script"))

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
from aurora import sys_health, sys_sleep  # noqa: E402
from aurora.api import core  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

calls: list = []


class Done:
    returncode, stdout, stderr = 0, "", ""


def fake_run(cmd, **kw):
    calls.append(cmd[1:])
    return Done()


used = {"mib": 20000}
sys_sleep._run = fake_run
sys_sleep._gpus = lambda: [{"index": 0, "used_mib": used["mib"], "total_mib": 24576, "free_mib": 24576 - used["mib"]}]
sys_sleep._slots_idle = lambda c: True
sys_sleep._release = lambda: None
sys_sleep._llm_ok = lambda c: True
sys_sleep._health = lambda c: {"level": "ok", "problems": []}
sys_health.lock_holder = lambda c: ""

tok = {n: core.devices.register(f"{n} phone", "ua", user=n)[0] for n in ("boss", "guest")}
client = TestClient(svc_api.app)
H = {n: {"Authorization": f"Bearer {t}"} for n, t in tok.items()}
out: dict = {}


def call(who, method, path):
    return client.request(method, path, headers=H[who], json={})


def settle(want: bool) -> dict:
    end = time.monotonic() + 30
    while time.monotonic() < end:
        s = call("boss", "GET", "/v1/aurora/sleep").json()
        if s["asleep"] == want and not s["working"]:
            return s
        time.sleep(0.1)
    return s


out["guest"] = [call("guest", m, p).status_code for m, p in
                (("GET", "/v1/aurora/sleep"), ("POST", "/v1/aurora/sleep"), ("POST", "/v1/aurora/wake"))]
out["before"] = call("boss", "GET", "/v1/aurora/sleep").json()["asleep"]
out["post_sleep"] = call("boss", "POST", "/v1/aurora/sleep").status_code
used["mib"] = 500                                            # the reasoner and the encoder gave their memory back
s = settle(True)
out["asleep"] = {k: s.get(k) for k in ("asleep", "phase", "stopped", "freed_mib", "by")}
out["again"] = call("boss", "POST", "/v1/aurora/sleep").status_code      # asleep already: said, nothing done
out["post_wake"] = call("boss", "POST", "/v1/aurora/wake").status_code
s = settle(False)
out["awake"] = {"asleep": s["asleep"], "healthy": (s["last_wake"] or {}).get("healthy")}
out["calls"] = calls
print(json.dumps(out))
