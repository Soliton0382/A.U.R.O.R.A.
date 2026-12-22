# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N178 step 5, end to end without a desktop: root's verifier and hub (real), the owner's runner (real plan_session)
on a socketpair, the bench's lib_plan simulated by a thread that runs the real executor on a fake app."""
import copy
import json
import os
import shutil
import socket
import threading
import time
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from desk import element_table, runner as R, runner_hub as H, verifier as V, verifier_service as S
from desk.bench import lib_plan as LP

LIB = Path(__file__).resolve().parents[1] / "desk" / "library"
UID, ME, EDITOR = 997, os.getuid(), "/usr/bin/kate"
FRAME = [0, 0, 1000, 800]
RAW = [{"role": "entry", "name": "Titolo", "x": 10, "y": 10, "w": 200, "h": 20, "value": "Relazione"},
       {"role": "push button", "name": "Grassetto", "x": 300, "y": 10, "w": 40, "h": 20}]


class FakeLib:
    """lib_plan inside the bench: writes the table, waits for plan.json, runs it with the real executor."""

    def __init__(self, work: Path, app_raw):
        self.work, self.app_raw, self.done, self.rc = work, app_raw, [], None
        threading.Thread(target=self._go, daemon=True).start()

    def _go(self):
        """lib_plan's session loop: table-k, plan-k, result-k, then the table after as table-(k+1); end.json."""
        raw, k, fin = copy.deepcopy(RAW), 0, {"state": "done", "why": "no further plan"}
        while k < LP.MAX_PLANS:
            LP._write(self.work / f"table-{k}.json", {"exe": EDITOR, "pid": 4242, "frame": FRAME, "raw": raw})
            end = time.monotonic() + (10 if k == 0 else 3)
            while not (self.work / f"plan-{k}.json").exists() and time.monotonic() < end:
                time.sleep(0.05)
            if not (self.work / f"plan-{k}.json").exists():
                fin = {"state": "stopped", "why": "no approved plan in time"} if k == 0 else fin
                break
            plan = json.loads((self.work / f"plan-{k}.json").read_text())
            table = element_table.build("kate", 4242, tuple(FRAME), copy.deepcopy(raw))
            out = LP.execute(plan["lines"], table, lambda: (copy.deepcopy(self.app_raw[0]), [f"n{i + 1}" for i in range(len(self.app_raw[0]))]),
                             lambda c, n: self.done.append((c.verb, n)), sleep=lambda s: None)
            LP._write(self.work / f"result-{k}.json", out)
            if out["state"] != "done":
                fin = {"state": "stopped", "why": out["why"]}
                break
            raw, k = copy.deepcopy(self.app_raw[0]), k + 1   # the app as it is now: the next plan's table
        LP._write(self.work / "end.json", fin)
        self.rc = 0

    def poll(self):
        return self.rc

    def kill(self):
        self.rc = -9

    def wait(self):
        return self.rc


@pytest.fixture
def world(tmp_path, monkeypatch):
    key, phone = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    lib = tmp_path / "library"
    shutil.copytree(LIB, lib)
    v = V.Verifier(library=lib, signed={}, key=key, aurora_uid=UID, home=tmp_path, allowed=[tmp_path],
                   log_path=tmp_path / "v.log", app_key=phone.public_key(), runner_uid=ME, plan_apps=[EDITOR],
                   proc_info=lambda pid: (EDITOR, ME))
    pub = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    hub = H.Hub(ME, pub)
    hub.on_table = S.on_table(v)
    root_end, runner_end = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    assert hub.attach(root_end)
    assert json.loads(runner_end.recv(4096))["type"] == "hello"
    fakes = []

    def popen(argv, **kw):
        fakes.append(FakeLib(Path(argv[argv.index("--work") + 1]), app_raw))
        return fakes[-1]
    app_raw = [copy.deepcopy(RAW)]
    monkeypatch.setattr(R.subprocess, "Popen", popen)
    return v, hub, phone, key, runner_end, tmp_path, fakes, app_raw


def runner_side(world, results):
    v, hub, phone, key, conn, tmp, fakes, _ = world
    msg, anc, _f, _ = conn.recvmsg(16, socket.CMSG_SPACE(8))
    fds = [fd for lvl, kind, d in anc for fd in __import__("struct").unpack(f"{len(d) // 4}i", d)]
    assert msg == b"plan\n" and len(fds) == 2
    rec = R.check_signed(fds[0], key.public_key(), "plan_open")
    os.close(fds[0])

    def tell(m):
        conn.sendall(json.dumps(m).encode() + b"\n")
    results.append(R.plan_session(rec, conn, key.public_key(), tell, "wayland-x", tmp / "work", fds[1],
                                  R.Register(tmp / "reg.json")))
    os.close(fds[1])


def wait_for(f, s=5.0, show=lambda: None):
    end = time.monotonic() + s
    while time.monotonic() < end:
        if (x := f()):
            return x
        time.sleep(0.05)
    raise AssertionError(f"timed out: {show()}")


def ask(v, hub, line):
    return S.serve(v, UID, json.dumps(line).encode(), hub)


def test_a_plan_goes_round_the_whole_way(world):
    v, hub, phone, key, conn, tmp, fakes, _ = world
    results = []
    t = threading.Thread(target=runner_side, args=(world, results), daemon=True)
    t.start()
    o = ask(v, hub, {"op": "plan_open", "exe": EDITOR})
    assert o["status"] == "opening"
    st = wait_for(lambda: (x := ask(v, hub, {"op": "plan_table", "session": o["session"]})).get("table_id") and x)
    assert any("Grassetto" in ln for ln in st["lines"])
    a = ask(v, hub, {"op": "plan_request", "table_id": st["table_id"], "plan": 'type #1 "Ciao"\npress #2'})
    assert a["status"] == "approve"
    rho = phone.sign(a["r"].encode(), ec.ECDSA(hashes.SHA256())).hex()
    d = ask(v, hub, {"op": "plan_answer", "number": a["number"], "rho": rho})
    assert d["status"] == "delivered" and d["session"] == o["session"]
    t.join(10)
    assert results == [{"state": "done", "why": "no further plan"}]
    assert fakes[0].done == [("type", "n1"), ("press", "n2")]
    end = wait_for(lambda: (x := ask(v, hub, {"op": "plan_table", "session": o["session"]})).get("state") == "done" and x)
    assert end["last"]["state"] == "done" and end["done"] == 1 and hub.busy_now() is None


def test_plans_in_a_row_each_on_the_table_the_one_before_left(world):
    v, hub, phone, key, conn, tmp, fakes, app_raw = world
    results = []
    t = threading.Thread(target=runner_side, args=(world, results), daemon=True)
    t.start()
    o = ask(v, hub, {"op": "plan_open", "exe": EDITOR})
    show = lambda: ask(v, hub, {"op": "plan_table", "session": o["session"]})          # noqa: E731
    st = wait_for(lambda: (x := show()).get("table_id") and x, show=show)
    a = ask(v, hub, {"op": "plan_request", "table_id": st["table_id"], "plan": "press #2"})
    rho = phone.sign(a["r"].encode(), ec.ECDSA(hashes.SHA256())).hex()
    # the press opened a new editor: the app now has a third element
    app_raw[0] = copy.deepcopy(RAW) + [{"role": "text", "name": "Senza nome", "x": 10, "y": 100, "w": 600, "h": 300}]
    assert ask(v, hub, {"op": "plan_answer", "number": a["number"], "rho": rho})["status"] == "delivered"
    st2 = wait_for(lambda: (x := show()).get("table_id") and x.get("done") == 1 and x, show=show)
    assert st2["table_id"] != st["table_id"] and any("Senza nome" in ln for ln in st2["lines"])
    num = next(ln.split()[0] for ln in st2["lines"] if "Senza nome" in ln)
    old = ask(v, hub, {"op": "plan_request", "table_id": st["table_id"], "plan": f'type {num} "x"'})
    assert old["status"] == "refused"                                             # the spent table: never again
    a2 = ask(v, hub, {"op": "plan_request", "table_id": st2["table_id"], "plan": f'type {num} "Ciao"'})
    assert a2["status"] == "approve", a2
    rho2 = phone.sign(a2["r"].encode(), ec.ECDSA(hashes.SHA256())).hex()
    assert ask(v, hub, {"op": "plan_answer", "number": a2["number"], "rho": rho2})["status"] == "delivered"
    t.join(15)
    assert fakes[0].done == [("press", "n2"), ("type", "n3")]
    assert results == [{"state": "done", "why": "no further plan"}]
    wait_for(lambda: hub.busy_now() is None, show=lambda: hub.busy_now())          # the hub reads the end line
    assert show()["done"] == 2


def test_the_runner_refuses_a_record_for_another_table(world):
    v, hub, phone, key, conn, tmp, fakes, _ = world
    results = []
    t = threading.Thread(target=runner_side, args=(world, results), daemon=True)
    t.start()
    o = ask(v, hub, {"op": "plan_open", "exe": EDITOR})
    st = wait_for(lambda: (x := ask(v, hub, {"op": "plan_table", "session": o["session"]})).get("table_id") and x,
                  show=lambda: (o, ask(v, hub, {"op": "plan_table", "session": o.get("session")})))
    rec = {"type": "plan_record", "number": 1, "pc": v.machine, "owner_uid": ME, "target": "virtual",
           "app": {"exe": EDITOR, "pid": 4242}, "table_id": st["table_id"], "table_sha256": "0" * 64,
           "lines": [{"cmd": "press #2", "class": "scrive in locale"}], "run_s": 120, "expires": time.time() + 30}
    rb = json.dumps(rec).encode()
    assert hub.deliver_plan(o["session"], rb, key.sign(rb, ec.ECDSA(hashes.SHA256())))
    t.join(10)
    assert results[0]["state"] == "stopped" and "not the table this session read" in results[0]["why"]
    assert fakes[0].done == []


def test_the_window_changing_after_approval_stops_before_acting(world):
    v, hub, phone, key, conn, tmp, fakes, app_raw = world
    app_raw[0][1]["name"] = "Elimina"                      # between the table and the run
    results = []
    t = threading.Thread(target=runner_side, args=(world, results), daemon=True)
    t.start()
    o = ask(v, hub, {"op": "plan_open", "exe": EDITOR})
    st = wait_for(lambda: (x := ask(v, hub, {"op": "plan_table", "session": o["session"]})).get("table_id") and x)
    a = ask(v, hub, {"op": "plan_request", "table_id": st["table_id"], "plan": "press #2"})
    rho = phone.sign(a["r"].encode(), ec.ECDSA(hashes.SHA256())).hex()
    assert ask(v, hub, {"op": "plan_answer", "number": a["number"], "rho": rho})["status"] == "delivered"
    t.join(10)
    assert results[0]["state"] == "stopped" and "name changed" in results[0]["why"] and fakes[0].done == []


def test_a_second_session_waits_and_an_app_not_allowed_never_opens(world):
    v, hub, *_ = world
    assert ask(v, hub, {"op": "plan_open", "exe": "/usr/bin/konsole"})["status"] == "refused"
    assert ask(v, hub, {"op": "plan_open", "exe": EDITOR})["status"] == "opening"
    o2 = ask(v, hub, {"op": "plan_open", "exe": EDITOR})
    assert o2["status"] == "not_delivered" and "busy" in o2["why"]
