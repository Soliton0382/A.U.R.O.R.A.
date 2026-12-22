# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N178 step 5: root's verifier for free plans (desk/verifier.py, plan_r / plan_record; design v2 F1–F10).
The runner's table, Aurora's plan, the phone simulated by an EC key; the process read from a fake /proc."""
import json
import shutil
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from desk import verifier as V

LIB = Path(__file__).resolve().parents[1] / "desk" / "library"
UID, OWNER = 997, 1000
EDITOR = "/usr/bin/kate"
FRAME = (0, 0, 1000, 800)
RAW = [{"role": "entry", "name": "Titolo", "x": 10, "y": 10, "w": 200, "h": 20, "value": "Relazione"},
       {"role": "push button", "name": "Grassetto", "x": 300, "y": 10, "w": 40, "h": 20},
       {"role": "push button", "name": "Salva", "x": 400, "y": 10, "w": 40, "h": 20},
       {"role": "password text", "name": "Password", "x": 10, "y": 50, "w": 200, "h": 20, "value": "segreta"}]
PROCS = {4242: (EDITOR, OWNER), 4243: ("/usr/bin/konsole", OWNER), 4244: (EDITOR, 0)}


def proc_info(pid):
    if pid not in PROCS:
        raise V.Refused("no such process")
    return PROCS[pid]


@pytest.fixture
def world(tmp_path):
    lib = tmp_path / "library"
    shutil.copytree(LIB, lib)
    home = tmp_path / "home"
    (home / "Documenti").mkdir(parents=True)
    key, phone = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    now = [1_800_000_000.0]
    v = V.Verifier(library=lib, signed={}, key=key, aurora_uid=UID, home=home, allowed=[home / "Documenti"],
                   log_path=tmp_path / "root" / "verifier.log", app_key=phone.public_key(), clock=lambda: now[0],
                   runner_uid=OWNER, plan_apps=[EDITOR], machine="pc-test", proc_info=proc_info)
    return v, key, phone, now, tmp_path / "root" / "verifier.log"


def sign(phone, b: bytes) -> bytes:
    return phone.sign(b, ec.ECDSA(hashes.SHA256()))


def table(v, pid=4242, uid=OWNER):
    return v.table_put(uid, pid, FRAME, RAW)


def test_a_plan_on_the_runner_s_table_is_approved_on_the_phone_once(world):
    v, key, phone, now, log = world
    t = table(v)
    assert t["status"] == "ok" and not any("segreta" in line for line in t["lines"])     # the password's value never
    a = v.plan_request(UID, t["table_id"], 'type #1 "Relazione mensile"\npress #2\ndone "fatto"')
    assert a["status"] == "approve"
    key.public_key().verify(a["sig"], a["r"], ec.ECDSA(hashes.SHA256()))
    r = json.loads(a["r"])
    assert r["type"] == "plan_r" and r["pc"] == "pc-test" and r["app"] == {"exe": EDITOR, "pid": 4242}
    assert r["owner_uid"] == OWNER and r["target"] == "virtual" and r["class"] == "scrive in locale"
    assert [x["cmd"] for x in r["lines"]] == ['type #1 "Relazione mensile"', "press #2", 'done "fatto"']
    assert r["lines"][1]["identity"][:2] == ["push button", "Grassetto"] and "Grassetto" in r["summary"]
    run = v.plan_answer(UID, r["number"], sign(phone, a["r"]))
    assert run["status"] == "run"
    rec, sig = run["record"]
    key.public_key().verify(sig, rec, ec.ECDSA(hashes.SHA256()))
    rec = json.loads(rec)
    assert rec["type"] == "plan_record" and rec["lines"] == r["lines"] and rec["run_s"] == V.PLAN_RUN_S
    assert rec["table_sha256"] == r["table_sha256"] and rec["expires"] == now[0] + V.RECORD_S
    assert v.plan_answer(UID, r["number"], sign(phone, a["r"]))["status"] == "refused"          # once
    assert v.plan_request(UID, t["table_id"], "press #2")["status"] == "refused"               # one plan per table
    text = log.read_text()
    assert "Relazione" not in text and "segreta" not in text                                 # never values in the log


def test_only_the_runner_gives_tables_and_only_of_allowed_executables_of_the_owner(world):
    v = world[0]
    assert table(v, uid=UID)["status"] == "refused"                       # Aurora cannot hand root a table (F1)
    assert "not allowed" in table(v, pid=4243)["why"]                     # a terminal, by executable (F5)
    assert "not the owner's" in table(v, pid=4244)["why"]                 # a root-owned window
    assert table(v, pid=9999)["status"] == "refused"
    v.plan_apps = []
    assert "plan_apps" in table(v)["why"]                                 # nothing configured: no free plan at all
    v.plan_apps = [EDITOR]
    assert v.table_put(OWNER, 4242, FRAME, [{"role": "entry"}] * 400)["status"] == "refused"


def test_root_classifies_with_its_own_code_and_refuses_what_v1_does_not_allow(world):
    v = world[0]
    tid = table(v)["table_id"]
    for plan, why in [("press #3", "Salva"), ("key ctrl+s", "keys"), ("press #9", "not in the table"),
                      ('type #1 "rm -rf /"', "dangerous"), ("", "empty"), ("type #1 x" * 2000, "too long"),
                      ("premi #2\nfrobnicate", "")]:
        a = v.plan_request(UID, tid, plan)
        assert a["status"] == "refused", plan
        assert why.lower() in a["why"].lower(), (plan, a["why"])
    assert v.plan_request(UID, "nope", "press #2")["status"] == "refused"
    assert v.plan_request(OWNER, tid, "press #2")["why"] == "only Aurora's user asks"
    assert "not desktop" in v.plan_request(UID, tid, "press #2", target="desktop")["why"]   # not the session's


def test_caps_one_open_plan_six_an_hour_and_a_pause_after_a_no(world):
    v, key, phone, now, log = world
    tid = table(v)["table_id"]
    a = v.plan_request(UID, tid, "press #2")
    assert a["status"] == "approve"
    assert "one plan at a time" in v.plan_request(UID, tid, "press #2")["why"]
    n = json.loads(a["r"])["number"]
    assert v.plan_decline(UID, n, sign(phone, a["r"]))["status"] == "refused"      # «no» must be signed as a «no»
    assert v.plan_decline(UID, n, sign(phone, b"decline:" + a["r"]))["status"] == "declined"
    assert "paused" in v.plan_request(UID, tid, "press #2")["why"]
    now[0] += V.PLAN_PAUSE_S + 1
    tid = table(v)["table_id"]
    for i in range(V.PLAN_PER_HOUR - 1):                     # the declined one counted: 6 asked in the hour
        a = v.plan_request(UID, tid, "press #2")
        assert a["status"] == "approve", (i, a)
        now[0] += V.EXPIRY_S + 1                             # left to expire on the phone
        tid = table(v)["table_id"]
    assert "an hour" in v.plan_request(UID, tid, "press #2")["why"]


def test_an_expired_or_foreign_answer_runs_nothing(world):
    v, key, phone, now, log = world
    tid = table(v)["table_id"]
    a = v.plan_request(UID, tid, "press #2")
    n = json.loads(a["r"])["number"]
    other = ec.generate_private_key(ec.SECP256R1())
    assert v.plan_answer(UID, n, sign(other, a["r"]))["status"] == "refused"
    assert v.plan_answer(OWNER, n, sign(phone, a["r"]))["status"] == "refused"
    now[0] += V.EXPIRY_S + 1
    assert v.plan_answer(UID, n, sign(phone, a["r"]))["why"] == "expired"


def test_never_trusted_and_the_gate_is_asked_again_at_the_answer(world):
    v, key, phone, now, log = world
    v.trust = {"anything": {"id": "anything", "per_day": 99}}                 # a trust list exists: plans ignore it
    tid = table(v)["table_id"]
    a = v.plan_request(UID, tid, "press #2")
    assert a["status"] == "approve"
    v.gate = lambda target, own=None: "the brake is on"
    run = v.plan_answer(UID, json.loads(a["r"])["number"], sign(phone, a["r"]))
    assert run["status"] == "refused" and "brake" in run["why"]


def test_the_socket_answers_plan_ops_and_hands_nothing_to_the_runner_yet(world):
    from desk import verifier_service as S
    v, key, phone, now, log = world
    tid = table(v)["table_id"]
    a = S.serve(v, UID, json.dumps({"op": "plan_request", "table_id": tid, "plan": "press #2"}).encode())
    assert a["status"] == "approve" and isinstance(a["number"], int)
    rho = sign(phone, a["r"].encode("utf-8")).hex()
    out = S.serve(v, UID, json.dumps({"op": "plan_answer", "number": a["number"], "rho": rho}).encode())
    assert out["status"] == "not_delivered" and "runner" in out["why"]       # fail closed until the runner's contract
    assert S.serve(v, UID, b'{"op": "plan_request", "table_id": 3}')["status"] == "error"


def test_review6_the_mouse_is_signed_in_the_session_the_plan_the_record_and_said_on_the_phone(world):
    v, key, phone, now, log = world
    assert v.session_open(UID, EDITOR, pointer="yes")["status"] == "refused"           # a bool, nothing else
    o = v.session_open(UID, EDITOR, pointer=True)
    assert o["status"] == "open" and json.loads(o["record"][0])["pointer"] is True
    t = table(v)
    a = v.plan_request(UID, t["table_id"], "press #2")
    r = json.loads(a["r"])
    assert r["pointer"] is True and "Mouse: sì" in r["summary"]
    rec = json.loads(v.plan_answer(UID, r["number"], sign(phone, a["r"]))["record"][0])
    assert rec["pointer"] is True
    v.session_open(UID, EDITOR)                                                        # a new session, no mouse
    t = table(v)
    r = json.loads(v.plan_request(UID, t["table_id"], "press #2")["r"])
    assert r["pointer"] is False and "Mouse" not in r["summary"]


def test_review6_the_runner_refuses_a_record_whose_mouse_is_not_the_session_s():
    from desk import runner as R
    with pytest.raises(R.Refused, match="mouse"):
        R.plan_ok({"pointer": True, "app": {}}, {"exe": EDITOR, "pointer": False, "table": None} | {"table": {"pid": 1, "frame": [0, 0, 1, 1], "raw": []}})


def test_desktop_target_a_session_on_the_owner_s_desktop_needs_it_on_and_the_gate_and_stays_there(world):
    v, key, phone, now, log = world
    v.targets = ("virtual",)
    assert "off on this computer" in v.session_open(UID, EDITOR, pointer=True, target="desktop")["why"]
    assert "unknown" in v.session_open(UID, EDITOR, target="real")["why"]
    v.targets = ("virtual", "desktop")
    v.gate = lambda t, own=None: "no recent heartbeat" if t == "desktop" else None
    assert "heartbeat" in v.session_open(UID, EDITOR, target="desktop")["why"]
    v.gate = None
    o = v.session_open(UID, EDITOR, pointer=True, target="desktop")
    assert json.loads(o["record"][0])["target"] == "desktop"
    t = table(v)
    assert "not virtual" in v.plan_request(UID, t["table_id"], "press #2", "virtual")["why"]
    a = v.plan_request(UID, t["table_id"], "press #2")
    r = json.loads(a["r"])
    assert r["target"] == "desktop" and "Dove: il TUO desktop" in r["summary"] and "Mouse: sì" in r["summary"]
    rec = json.loads(v.plan_answer(UID, r["number"], sign(phone, a["r"]))["record"][0])
    assert rec["target"] == "desktop" and rec["pointer"] is True


def test_c1019_a_plan_s_own_session_is_not_busy_for_it_but_another_run_is():
    from types import SimpleNamespace
    from desk import verifier_service as S
    hub = SimpleNamespace(busy_now=lambda: 41)
    gate = S.make_gate(SimpleNamespace(why_not=lambda t: None), hub)
    assert gate("desktop", own=41) is None                       # its own session: the plan may go
    assert gate("desktop", own=40) == "busy: a run is going on"   # another run: refused
    assert gate("desktop") == "busy: a run is going on"           # a procedure (no session): refused
    hub.busy_now = lambda: None
    assert S.make_gate(SimpleNamespace(why_not=lambda t: "the brake is on"), hub)("desktop", own=41) == "the brake is on"
