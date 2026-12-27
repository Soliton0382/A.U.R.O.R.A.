# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Run by test_n197_f2_family.py in its own process (the API keeps state in its modules): a fake multi-user
installation with `boss` (the admin), `pico` (a kid of 7) and `nova` (a teen of 15). argv: the root. Prints one JSON
line of results. Made-up people."""
import datetime as dt
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent / "script"))

from aurora import sys_config as C  # noqa: E402

root = Path(sys.argv[1])
base = C.load(root / ".env", check_root=False)
(base.path("AURORA_STATUS_DIR")).mkdir(parents=True, exist_ok=True)
(base.path("AURORA_STATUS_DIR") / "users_layout.json").write_text(json.dumps({"layout": 1, "admin": "boss"}))
from aurora.sys_users import Users  # noqa: E402
from aurora import sys_users_layout as L  # noqa: E402

users = Users(base)
for n, role in (("boss", "admin"), ("pico", "user"), ("nova", "user"), ("lulu", "user")):
    users.add(n, role, f"{n}'s long password")
    L.make_home(base, n)
C._cached = C._view(base)

import svc_api  # noqa: E402
from aurora import sys_age_time as _T0  # noqa: E402
_T0.quiet = lambda rules, now: False     # C1150: a fixed clock — an invented child is never in its quiet hours by chance
from aurora import sec_hostfw  # noqa: E402
from aurora.api import core  # noqa: E402
from aurora.sys_family import FAMILY_COOKIE  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

sec_hostfw.block = lambda *a, **k: {"ok": False}        # a lockout here never reaches this machine's firewall
client = lambda: TestClient(svc_api.app, base_url="https://testserver")       # noqa: E731
tok = {n: core.devices.register(f"{n} phone", "ua", user=n)[0] for n in ("boss", "pico", "nova", "lulu")}
H = {n: {"Authorization": f"Bearer {t}"} for n, t in tok.items()}
today = dt.date.today()
born = lambda years: today.replace(year=today.year - years, day=1).isoformat()   # noqa: E731
out = {}
c = client()
c.put("/v1/aurora/users/pico/age", headers=H["boss"], json={"birth": born(7)})
c.put("/v1/aurora/users/nova/age", headers=H["boss"], json={"birth": born(15)})
c.put("/v1/aurora/users/lulu/age", headers=H["boss"], json={"birth": born(9)})
c.put("/v1/aurora/users/lulu/pin", headers=H["boss"], json={"pin": "736251"})
# audit 26 Dec: C1120 a floor only for a minor, never the admin's; C1122 a body that is no object
out["floor_admin"] = c.put("/v1/aurora/users/boss/age", headers=H["boss"], json={"birth": "1980-01-01", "band_floor": "kids"}).status_code
out["floor_teen"] = c.put("/v1/aurora/users/nova/age", headers=H["boss"], json={"birth": born(15), "band_floor": "kids"}).json()["band"]
c.put("/v1/aurora/users/nova/age", headers=H["boss"], json={"birth": born(15)})
out["body_list"] = c.put("/v1/aurora/users/pico/pin", headers=H["boss"], json=[1]).status_code
out["pin_by_kid"] = c.put("/v1/aurora/users/pico/pin", headers=H["pico"], json={"pin": "1234"}).status_code
out["pin_set"] = c.put("/v1/aurora/users/pico/pin", headers=H["boss"], json={"pin": "4821"}).json()
out["pin_teen"] = c.put("/v1/aurora/users/nova/pin", headers=H["boss"], json={"pin": "4821"}).status_code
out["pin_admin"] = c.put("/v1/aurora/users/boss/pin", headers=H["boss"], json={"pin": "4821"}).status_code
out["pin_bad"] = c.put("/v1/aurora/users/pico/pin", headers=H["boss"], json={"pin": "12a4"}).status_code
out["family_by_kid"] = c.post("/v1/aurora/family/devices", headers=H["pico"], json={"name": "x"}).status_code

# a browser that is no family device
stranger = client()
out["profiles_stranger"] = stranger.get("/v1/aurora/family/profiles").status_code
out["login_stranger"] = stranger.post("/v1/aurora/family/login", json={"name": "pico", "pin": "4821"}).status_code
out["forged_cookie"] = client().get("/v1/aurora/family/profiles", cookies={FAMILY_COOKIE: "x" * 43}).status_code

# the admin marks the tablet as the family's
tablet = client()
r = tablet.post("/v1/aurora/family/devices", headers=H["boss"], json={"name": "kitchen tablet"})
out["family_add"] = r.status_code
fam = r.cookies.get(FAMILY_COOKIE)
out["family_cookie_alone_is_no_session"] = client().get("/v1/aurora/me", cookies={FAMILY_COOKIE: fam}).status_code
out["profiles"] = sorted(tablet.get("/v1/aurora/family/profiles").json()["profiles"])
out["login_list"] = tablet.post("/v1/aurora/family/login", json=[]).status_code
out["teen_by_pin"] = tablet.post("/v1/aurora/family/login", json={"name": "nova", "pin": "4821"}).status_code
out["admin_by_pin"] = tablet.post("/v1/aurora/family/login", json={"name": "boss", "pin": "4821"}).status_code
r = tablet.post("/v1/aurora/family/login", json={"name": "pico", "pin": "4821"})
out["kid_login"] = [r.status_code, r.json().get("user")]
out["kid_me"] = tablet.get("/v1/aurora/me").json()["name"]
out["kid_users_page"] = tablet.get("/v1/aurora/users").status_code
out["kid_device_kind"] = [d.get("kind") for d in core.devices.list() if d.get("user") == "pico" and d["name"].endswith("(PIN)")]
# wrong PINs: PIN_FAILS per profile, then even the right one is refused for the window
from aurora.sys_family import PIN_FAILS  # noqa: E402
out["wrong"] = [tablet.post("/v1/aurora/family/login", json={"name": "pico", "pin": "0000"}).status_code
                for _ in range(PIN_FAILS)]
out["after_lock"] = tablet.post("/v1/aurora/family/login", json={"name": "pico", "pin": "4821"}).status_code
# C1124: those wrong PINs never locked the tablet's address (its ceiling here is 5: counted, 5 wrong PINs and the forged cookie would be 6): another kid still gets in
tablet2 = client()
r = tablet2.post("/v1/aurora/family/login", json={"name": "lulu", "pin": "736251"}, cookies={FAMILY_COOKIE: fam})
out["other_kid_after_lock"] = r.status_code
# C1121: a reset typed with capitals still logs the kid's sessions out
out["reset_caps"] = c.post("/v1/aurora/users/Lulu/password", headers=H["boss"], json={"password": "lulu's new long password"}).json()["logged_out"]
out["lulu_after_reset"] = tablet2.get("/v1/aurora/me").status_code
# C1119: the PIN removed ends the PIN session at once
tablet2.post("/v1/aurora/family/login", json={"name": "lulu", "pin": "736251"}, cookies={FAMILY_COOKIE: fam})
out["lulu_in"] = tablet2.get("/v1/aurora/me").status_code
out["pin_off"] = c.put("/v1/aurora/users/lulu/pin", headers=H["boss"], json={"pin": ""}).json()["sessions_ended"]
out["lulu_after_pin_off"] = tablet2.get("/v1/aurora/me").status_code
out["pico_before_revoke"] = tablet.get("/v1/aurora/me").status_code
# revoked: the tablet is no family device any more
fid = c.get("/v1/aurora/family/devices", headers=H["boss"]).json()["devices"][0]["id"]
out["revoke"] = c.delete(f"/v1/aurora/family/devices/{fid}", headers=H["boss"]).status_code
out["profiles_after_revoke"] = tablet.get("/v1/aurora/family/profiles").status_code
out["pico_after_revoke"] = tablet.get("/v1/aurora/me").status_code          # C1118: its PIN sessions end with it
# the PIN ends with the band: pico kept as a kid until the admin removes the PIN, then no PIN login
out["pin_removed"] = c.put("/v1/aurora/users/pico/pin", headers=H["boss"], json={"pin": ""}).json()["has_pin"]
# C1129: the password login's table full of names still counting never forgets one: a new name is refused from outside
import time as _t  # noqa: E402
from aurora.api import users as _U  # noqa: E402
_U._name_fails.clear()
_U._name_fails.update({f"n{i}": [_t.time()] for i in range(_U.NAMES_KEPT)})
_U._name_failed("newcomer")
out["names_kept_n0"] = "n0" in _U._name_fails and "newcomer" not in _U._name_fails
out["names_full_login"] = client().post("/v1/aurora/login", json={"name": "newcomer", "password": "x" * 12, "code": ""}).status_code
_U._name_fails.clear()
# N197 F3a (decision 7): the levels, set by the admin only, never above the band's ceiling; a minor's held action is
# the parent's: never approved by the minor, listed and decided by the admin
out["levels_over"] = c.put("/v1/aurora/users/lulu/age/levels", headers=H["boss"], json={"messages": 1}).status_code
out["levels_ok"] = c.put("/v1/aurora/users/lulu/age/levels", headers=H["boss"], json={"own_items": 1}).json()["levels"]
out["levels_by_kid"] = c.put("/v1/aurora/users/lulu/age/levels", headers=H["pico"], json={}).status_code
out["levels_admin"] = c.put("/v1/aurora/users/boss/age/levels", headers=H["boss"], json={}).status_code
from aurora import sys_context as _ctx  # noqa: E402
from aurora.sys_approvals import Approvals  # noqa: E402
with _ctx.acting_as("pico"):
    held = Approvals(core.cfg).request("tool_call", "write_local", "notes.note_add", "", {},
                                       {"plugin": "notes", "tool": "note_add", "arguments": {}, "parent": True})
out["family_list"] = [[a["user"], a["id"] == held["id"]] for a in
                      c.get("/v1/aurora/family/approvals", headers=H["boss"]).json()]
out["kid_self_approve"] = c.post(f"/v1/aurora/approvals/{held['id']}/approve", headers=H["pico"]).status_code
out["kid_lists_family"] = c.get("/v1/aurora/family/approvals", headers=H["pico"]).status_code
out["parent_decides"] = c.post(f"/v1/aurora/family/approvals/pico/{held['id']}/reject", headers=H["boss"]).json()
out["parent_on_adult"] = c.post(f"/v1/aurora/family/approvals/boss/{held['id']}/reject", headers=H["boss"]).status_code
# N197 F5a: the parent's page reads the family (admin only); a risk record naming a parent shows no message
from aurora import sec_risk as _risk  # noqa: E402
_risk.record(core.cfg, "pico", "kids", "abuse", False, ["boss"], "a made-up worry at school")
_risk.record(core.cfg, "pico", "kids", "abuse", True, [], "a made-up worry about a parent")
ov = c.get("/v1/aurora/family/overview", headers=H["boss"]).json()
out["ov_people"] = sorted(p["user"] for p in ov["people"])
out["ov_pico"] = next({k: p[k] for k in ("band", "minor", "risks", "waiting")} for p in ov["people"] if p["user"] == "pico")
out["ov_kid"] = c.get("/v1/aurora/family/overview", headers=H["pico"]).status_code
rk = c.get("/v1/aurora/family/risks", headers=H["boss"]).json()
out["risks"] = [[r["family_named"], r["message"]] for r in rk]
out["risks_kid"] = c.get("/v1/aurora/family/risks", headers=H["pico"]).status_code
# N197 F5c: the parental control — 🛟 assistance on by default for a minor, without an end, the parent's to turn off
pico = next(p for p in ov["people"] if p["user"] == "pico")
out["f5c_ov"] = [pico["parental"], pico["inside"], sorted(pico["usage"]), len(pico["usage"]["days"]),
                 next(p["parental"] for p in ov["people"] if p["user"] == "nova")]
out["f5c_kid_closes"] = c.post("/v1/aurora/assist/revoke", headers=H["pico"], json={}).status_code
out["f5c_kid_opens"] = c.post("/v1/aurora/assist/grant", headers=H["pico"], json={"hours": 8}).status_code
out["f5c_kid_sees"] = c.get("/v1/aurora/assist", headers=H["nova"]).json()["grant"]["parental"]
from aurora import sys_age_time as _T  # noqa: E402
_quiet, _T.quiet = _T.quiet, lambda rules, now: True     # a fixed clock: pico's quiet hours, whatever the time
out["f5c_kid_rests"] = c.get("/v1/aurora/calendar", headers=H["pico"]).status_code       # quiet all day: refused
out["f5c_enter"] = c.post("/v1/aurora/assist/enter", headers=H["boss"], json={"user": "pico"}).status_code
me_in = c.get("/v1/aurora/me", headers=H["boss"]).json()
out["f5c_inside"] = [me_in["assist"]["user"], me_in["assist"]["parental"],
                     c.get("/v1/aurora/calendar", headers=H["boss"]).status_code]        # the parent: no hours
out["f5c_leave"] = c.post("/v1/aurora/assist/leave", headers=H["boss"], json={}).json()["left"]
_T.quiet = _quiet
out["f5c_by_kid"] = c.put("/v1/aurora/users/pico/parental", headers=H["pico"], json={"on": False}).status_code
out["f5c_admin"] = c.put("/v1/aurora/users/boss/parental", headers=H["boss"], json={"on": False}).status_code
out["f5c_bad"] = c.put("/v1/aurora/users/pico/parental", headers=H["boss"], json={"on": "no"}).status_code
out["f5c_off"] = c.put("/v1/aurora/users/pico/parental", headers=H["boss"], json={"on": False}).json()["parental"]
out["f5c_enter_off"] = c.post("/v1/aurora/assist/enter", headers=H["boss"], json={"user": "pico"}).status_code
out["f5c_kid_opens_off"] = c.post("/v1/aurora/assist/grant", headers=H["pico"], json={"hours": 8}).status_code
c.post("/v1/aurora/assist/revoke", headers=H["pico"], json={})
out["f5c_on"] = c.put("/v1/aurora/users/pico/parental", headers=H["boss"], json={"on": True}).json()["parental"]
print(json.dumps(out))
