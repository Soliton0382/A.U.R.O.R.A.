# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Run by test_n189_f1_design.py in its own process (the API keeps state in its modules): N189 F1 through the API.
`boss` makes a design (an invented plate), sends a photo, the stand-in designer writes version 1, a dimension is
changed by hand, the version goes into his models; `guest` reaches none of it. Prints one JSON line."""
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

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
from aurora.api import core, printers_design  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from test_n189_f1_design import PLATE, Designer, photo, said  # noqa: E402

designer = Designer(said(PLATE))
printers_design.pipeline = lambda *a, **k: SimpleNamespace(llm=designer, _for=lambda role: designer)   # no cloud
tok = {n: core.devices.register(f"{n} phone", "ua", user=n)[0] for n in ("boss", "guest")}
client = TestClient(svc_api.app)
H = {n: {"Authorization": f"Bearer {t}"} for n, t in tok.items()}
out: dict = {}


def call(who, method, path, body=None, **kw):
    return client.request(method, path, headers=H[who], json=body, **kw)


r = call("boss", "POST", "/v1/aurora/designs3d", {"name": "staffa", "measures": "plate 40 × 25 mm"})
out["create"] = r.status_code
did = r.json()["design"]["id"]
out["photo"] = client.post(f"/v1/aurora/designs3d/{did}/photos", content=photo(),
                           headers={**H["boss"], "Content-Type": "application/octet-stream"}).status_code
out["guest_photo"] = client.post(f"/v1/aurora/designs3d/{did}/photos", content=photo(),
                                 headers={**H["guest"], "Content-Type": "application/octet-stream"}).status_code
out["generate"] = call("boss", "POST", f"/v1/aurora/designs3d/{did}/generate", {}).status_code
for _ in range(120):
    d = call("boss", "GET", f"/v1/aurora/designs3d/{did}").json()["design"]
    if d["state"] != "working":
        break
    time.sleep(0.5)
out["state"] = d["state"]
out["error"] = d.get("error", "")
out["sizes"] = [v["size_mm"] for v in d["versions"]]
pv = call("boss", "GET", f"/v1/aurora/designs3d/{did}/preview/1")
out["preview"] = [pv.status_code, pv.headers.get("content-type"), pv.content[:4] == b"\x89PNG"]
ph = call("boss", "GET", f"/v1/aurora/designs3d/{did}/photo/1")
out["photo_get"] = [ph.status_code, ph.headers.get("content-type")]
out["params"] = call("boss", "POST", f"/v1/aurora/designs3d/{did}/versions/1/params", {"values": {"depth": 30}}).status_code
out["params_bad"] = call("boss", "POST", f"/v1/aurora/designs3d/{did}/versions/1/params",
                         {"values": {"nope": 1}}).status_code
out["lib"] = call("boss", "POST", f"/v1/aurora/designs3d/{did}/versions/2/library").status_code
out["models"] = [(m["name"], m["licence"]["kind"]) for m in call("boss", "GET", "/v1/aurora/models3d").json()["models"]]
out["guest_list"] = call("guest", "GET", "/v1/aurora/designs3d").json()["designs"]
out["guest_get"] = call("guest", "GET", f"/v1/aurora/designs3d/{did}").status_code
out["guest_file"] = call("guest", "GET", f"/v1/aurora/designs3d/{did}/stl/1").status_code
out["guest_generate"] = call("guest", "POST", f"/v1/aurora/designs3d/{did}/generate", {}).status_code
out["guest_lib"] = call("guest", "POST", f"/v1/aurora/designs3d/{did}/versions/1/library").status_code
out["bad_what"] = call("boss", "GET", f"/v1/aurora/designs3d/{did}/measures/1").status_code
sl = call("boss", "POST", f"/v1/aurora/designs3d/{did}/versions/1/slice", {"axis": "z", "start": 0, "thick": 1})
out["slice"] = [sl.status_code, sl.json()["design"]["versions"][-1].get("size_mm") if sl.status_code == 200 else sl.text]
out["slice_bad"] = call("boss", "POST", f"/v1/aurora/designs3d/{did}/versions/1/slice", {"axis": "w"}).status_code
out["guest_slice"] = call("guest", "POST", f"/v1/aurora/designs3d/{did}/versions/1/slice", {}).status_code
out["guest_review"] = call("guest", "POST", f"/v1/aurora/designs3d/{did}/versions/1/review", {}).status_code
out["guest_weigh"] = call("guest", "POST", f"/v1/aurora/designs3d/{did}/versions/1/weigh", {}).status_code
out["guest_lighten"] = call("guest", "POST", f"/v1/aurora/designs3d/{did}/versions/1/lighten", {}).status_code
out["where"] = (root / "usr" / "boss" / "3d_models" / ".designs" / did / "design.json").is_file()
# 🗑️ the trash: guest reaches nothing, boss moves, restores, deletes for good
mid = call("boss", "GET", "/v1/aurora/models3d").json()["models"][0]["id"]
out["guest_trash_model"] = call("guest", "DELETE", f"/v1/aurora/models3d/{mid}").status_code
out["guest_trash_design"] = call("guest", "DELETE", f"/v1/aurora/designs3d/{did}").status_code
t1 = call("boss", "DELETE", f"/v1/aurora/models3d/{mid}").json()["trashed"]["id"]
t2 = call("boss", "DELETE", f"/v1/aurora/designs3d/{did}").json()["trashed"]["id"]
out["trash"] = sorted(i["kind"] for i in call("boss", "GET", "/v1/aurora/models3d/trash").json()["items"])
out["guest_trash"] = call("guest", "GET", "/v1/aurora/models3d/trash").json()["items"]
out["guest_restore"] = call("guest", "POST", f"/v1/aurora/models3d/trash/{t1}/restore").status_code
out["guest_purge"] = call("guest", "DELETE", f"/v1/aurora/models3d/trash/{t1}").status_code
out["restore"] = call("boss", "POST", f"/v1/aurora/models3d/trash/{t2}/restore").status_code
out["purge"] = call("boss", "DELETE", f"/v1/aurora/models3d/trash/{t1}").status_code
out["after"] = [len(call("boss", "GET", "/v1/aurora/models3d").json()["models"]),
                len(call("boss", "GET", "/v1/aurora/designs3d").json()["designs"]),
                call("boss", "GET", "/v1/aurora/models3d/trash").json()["items"]]
print(json.dumps(out))
