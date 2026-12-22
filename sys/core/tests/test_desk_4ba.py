# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 stage 4b part (a) (PRED_N157_4B 26149a25: R1, R1b, R6, R6b, R6c; PRED_N157_4Ba 13a51308: A1–A9, N4): root's
ceiling, the `do` list on the real desktop, the record's expiry, busy, the brake's latch on disk, the heartbeat, the
brake socket and descriptor, the runner's register, lib_run's mode by argument. Invented keys, folders and
procedures; socketpairs for the kernel's word. Nothing here touches a desktop."""
import hashlib
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
from argparse import ArgumentParser
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from desk import runner as R, runner_hub as H, verifier as V, verifier_service as S
from desk.bench import lib_mode as M

ME = os.getuid()
CORE = Path(__file__).resolve().parents[1]
LIB = CORE / "desk" / "library"
KCALC = "gen:linux/kcalc/calcola"
OUTSIDE = {"type": {"do": "type", "target": {"role": "text"}, "text": "x", "class": "scrive in locale"},
           "key": {"do": "key", "keys": ["Return"], "class": "scrive in locale"},
           "open_menu": {"do": "open_menu", "target": {"role": "menu", "name": "File"}, "class": "legge"},
           "read_list": {"do": "read_list", "target": {"role": "list item"}, "class": "legge"}}


def _signed(lib):
    return {"sys/core/desk/library/" + str(p.relative_to(lib)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in lib.rglob("*.json")}


@pytest.fixture
def world(tmp_path):
    lib = tmp_path / "library"
    shutil.copytree(LIB, lib)
    base = json.loads((lib / "linux" / "kcalc" / "calcola.json").read_text(encoding="utf-8"))
    for do, step in OUTSIDE.items():                   # calcola with its first step made one outside the list
        d = json.loads(json.dumps(base))
        d["id"] = f"gen:linux/kcalc/fuori-{do.replace('_', '-')}"
        d["steps"][0] = {"n": 1, **step}
        (lib / "linux" / "kcalc" / f"fuori-{do.replace('_', '-')}.json").write_text(json.dumps(d))
    (tmp_path / "home" / "Documenti").mkdir(parents=True)
    key, phone = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    now = [1_800_000_000.0]
    brake = H.Brake(ME, tmp_path / "state", clock=lambda: now[0])
    brake.heartbeat(True)

    def make(targets=("virtual", "desktop"), trust=None, pub="", gate=brake.why_not):
        return V.Verifier(library=lib, signed=_signed(lib), key=key, aurora_uid=ME, home=tmp_path / "home",
                          allowed=[tmp_path / "home" / "Documenti"], log_path=tmp_path / "root" / "verifier.log",
                          app_key=phone.public_key(), clock=lambda: now[0], targets=list(targets), gate=gate,
                          trust=trust, owner_public_hex=pub)
    return {"make": make, "key": key, "phone": phone, "now": now, "brake": brake, "lib": lib, "tmp": tmp_path}


def _rho(phone, r):
    return phone.sign(r, ec.ECDSA(hashes.SHA256()))


def _runner(hub):
    a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    assert hub.attach(b)
    a.recv(4096)
    return a


def _receive(a):
    msg, anc, _, _ = a.recvmsg(16, socket.CMSG_SPACE(8))
    data = anc[0][2]
    return msg, list(struct.unpack(f"{len(data) // 4}i", data))


def _until(cond, s=2.0):
    end = time.monotonic() + s
    while not cond() and time.monotonic() < end:
        time.sleep(0.01)
    return cond()


# ---- A1 (R1): the `do` list on the real desktop, at root and at the runner -----------------------------------------
def test_a1_root_refuses_every_do_outside_the_list_before_the_launch(world):
    v = world["make"]()
    got = [v.request(ME, f"gen:linux/kcalc/fuori-{d.replace('_', '-')}", {"espressione": "1"}, "desktop")
           for d in OUTSIDE]
    assert [g["status"] for g in got] == ["refused"] * 4
    assert all(f"on the real desktop not: {d}" in g["why"] for g, d in zip(got, OUTSIDE))
    assert v.request(ME, KCALC, {"espressione": "6*7"}, "desktop")["status"] == "approve"   # press, press_each, read
    assert v.request(ME, "gen:linux/kcalc/fuori-type", {"espressione": "1"}, "virtual")["status"] == "approve"


ROOT = ec.generate_private_key(ec.SECP256R1())


def _delivery(proc: bytes, target="desktop", number=7, expires=None):
    rec = json.dumps({"type": "record", "number": number, "procedure": KCALC, "values": {"espressione": "6*7"},
                      "sha256": hashlib.sha256(proc).hexdigest(), "target": target, "nonce": "n",
                      "expires": time.time() + 30 if expires is None else expires}, sort_keys=True).encode()
    body = {"record": rec.decode(), "sig": ROOT.sign(rec, ec.ECDSA(hashes.SHA256())).hex(), "procedure": proc.decode()}
    return H.sealed(json.dumps(body).encode())


def test_a1_the_runner_refuses_them_too(world):
    refused = 0
    for d in OUTSIDE:
        fd = _delivery((world["lib"] / "linux" / "kcalc" / f"fuori-{d.replace('_', '-')}.json").read_bytes())
        with pytest.raises(R.Refused, match=f"on the real desktop not: {d}"):
            R.check(fd, ROOT.public_key())
        refused += 1
        os.close(fd)
    assert refused == 4
    fd = _delivery((LIB / "linux" / "kcalc" / "calcola.json").read_bytes())
    assert R.check(fd, ROOT.public_key())[0]["target"] == "desktop"
    os.close(fd)
    assert R.DESKTOP_DO == V.DESKTOP_DO == M.DESKTOP_DO


# ---- A2 (R1b): the mode and root's sha256 by argument only; p4_measure never in real mode ----------------------------
def test_a2_mode_and_sha256_come_from_the_arguments_never_from_the_job_or_the_environment(monkeypatch):
    ap = ArgumentParser()
    M.add_args(ap)
    monkeypatch.setenv("N152_MODE", "real")
    a = ap.parse_args([])
    job = {"mode": "real", "sha256": "f" * 64, "proc_json": "{}"}
    assert a.mode == "virtual" and M.expected_sha(a, job) == "f" * 64            # the bench's own virtual runs only
    real = ap.parse_args(["--mode", "real", "--sha256", "a" * 64])
    assert M.expected_sha(real, job) == "a" * 64                                   # the job's ignored
    with pytest.raises(M.ModeRefused, match="by argument"):
        M.expected_sha(ap.parse_args(["--mode", "real"]), job)
    src = (CORE / "desk" / "bench" / "lib_run.py").read_text(encoding="utf-8")
    assert "lib_mode.expected_sha(a, j)" in src and 'j.get("sha256")' not in src and "N152_MODE" not in src


def test_a2_the_runner_takes_both_from_the_signed_record_and_writes_neither_in_the_job(tmp_path):
    rec = {"target": "desktop", "sha256": "b" * 64, "expires": 1.5, "number": 3}
    argv = R.lib_argv(rec, tmp_path, 9)
    assert argv[argv.index("--mode") + 1] == "real" and argv[argv.index("--sha256") + 1] == "b" * 64
    assert argv[argv.index("--brake-fd") + 1] == "9" and argv[argv.index("--expires") + 1] == "1.5"
    assert R.lib_argv(dict(rec, target="virtual"), tmp_path, 9)[argv.index("--mode") + 1] == "virtual"
    src = Path(R.__file__).read_text(encoding="utf-8")
    assert 'job = [{"proc_json": raw.decode("utf-8"), "params": rec["values"], "tag": "run", "locale": "it"}]' in src


def _system_gi() -> bool:
    return subprocess.run(["/usr/bin/python3", "-I", "-c", "import gi"], capture_output=True).returncode == 0 \
        if Path("/usr/bin/python3").exists() else False


@pytest.mark.skipif(not _system_gi(), reason="the system's Python with gi (libatspi), as the bench needs")
def test_a2_real_mode_never_imports_p4_measure_and_stops_before_the_bench(tmp_path):
    # part (b): without the desktop's addresses from the runner real mode stops before anything (never the session of
    # whoever runs the tests)
    env = {k: v for k, v in os.environ.items() if not k.startswith("N157_REAL_")}
    proc = (LIB / "linux" / "kcalc" / "calcola.json").read_text(encoding="utf-8")
    r, w = os.pipe()
    outs = []
    # C976: the system's Python and this one (no gi on GitHub's runner, nor in a .venv): the refusal needs no AT-SPI
    for py, job in [(py, job) for py in ("/usr/bin/python3", sys.executable)
                    for job in ([{"proc_json": proc, "params": {}, "input": "keys"}], [{"proc_json": proc, "params": {}}])]:
        (tmp_path / "job.json").write_text(json.dumps(job))
        p = subprocess.run([py, "-I", "-B", "-X", "importtime", str(CORE / "desk" / "bench" / "lib_run.py"),
                            "--scratch", str(tmp_path / "scratch"), "--job", str(tmp_path / "job.json"),
                            "--mode", "real", "--sha256", "c" * 64, "--brake-fd", str(r),
                            "--expires", str(time.time() + 30)], capture_output=True, text=True, pass_fds=(r,),
                           env=env)
        outs.append(p)
    os.close(r)
    os.close(w)
    assert [p.returncode for p in outs] == [3, 3, 3, 3], [p.stderr[-300:] for p in outs]
    assert all("no bench keys" in o.stderr for o in outs[0::2]) and all(M.NO_DESKTOP in o.stderr for o in outs[1::2])
    assert all("p4_measure" not in p.stderr and "ei_input" not in p.stderr for p in outs)
    assert not (tmp_path / "scratch").exists()                                     # the bench never prepared


# ---- A3 (R6): the ceiling, R's target at the answer, the record's expiry, a trusted one on the desktop -----------------
def test_a3_desktop_off_refused_three_times(world):
    v = world["make"](targets=("virtual",))
    got = [v.request(ME, KCALC, {"espressione": e}, "desktop") for e in ("1", "2*3", "4/2")]
    assert [g["status"] for g in got] == ["refused"] * 3 and all("is off on this computer" in g["why"] for g in got)
    assert v.request(ME, KCALC, {"espressione": "1"}, "elsewhere")["why"].startswith("unknown target")


def test_a3_r_for_the_desktop_answered_after_the_ceiling_went_off_is_refused(world):
    v, phone = world["make"](), world["phone"]
    outs = []
    for e in ("1", "2", "3"):
        v.targets = {"virtual", "desktop"}
        r = v.request(ME, KCALC, {"espressione": e}, "desktop")["r"]
        v.targets = {"virtual"}
        outs.append(v.answer(ME, json.loads(r)["number"], _rho(phone, r)))
    assert [o["status"] for o in outs] == ["refused"] * 3
    v.targets = {"virtual", "desktop"}
    r = v.request(ME, KCALC, {"espressione": "6*7"}, "desktop")["r"]
    out = v.answer(ME, json.loads(r)["number"], _rho(phone, r))
    rec = json.loads(out["record"][0])
    assert out["status"] == "run" and rec["target"] == "desktop" and rec["expires"] == world["now"][0] + V.RECORD_S


def test_a3_a_record_older_than_30_s_is_refused_three_times():
    proc = (LIB / "linux" / "kcalc" / "calcola.json").read_bytes()
    for late in (0.001, 1, 31):
        fd = _delivery(proc, expires=time.time() - late)
        with pytest.raises(R.Refused, match="expired"):
            R.check(fd, ROOT.public_key())
        os.close(fd)


def test_a3_n4_a_trusted_procedure_asked_for_the_desktop_goes_to_the_phone(world):
    owner = Ed25519PrivateKey.generate()
    digest = hashlib.sha256((world["lib"] / "linux" / "kcalc" / "calcola.json").read_bytes()).hexdigest()
    entries = [{"id": KCALC, "sha256": digest, "per_day": 50, "limits": {}}]
    body = json.dumps(entries, sort_keys=True, separators=(",", ":")).encode()
    v = world["make"](trust={"entries": entries, "signature": owner.sign(body).hex()},
                      pub=owner.public_key().public_bytes_raw().hex())
    assert [v.request(ME, KCALC, {"espressione": "1"}, "desktop")["status"] for _ in range(3)] == ["approve"] * 3
    assert v.request(ME, KCALC, {"espressione": "1"}, "virtual")["status"] == "trusted"     # the list still works


# ---- A4 (R6b): brake.sock — the owner's uid only; it never touches the runner ----------------------------------------
@pytest.mark.parametrize("wrong", [0, 1, 65534])
def test_a4_another_uid_is_refused_and_changes_nothing(tmp_path, wrong):
    if wrong == ME:
        wrong = ME + 1
    b = H.Brake(wrong, tmp_path)                       # the owner is someone else: this process is the wrong uid
    for msg in ({"op": "brake"}, {"op": "heartbeat", "shortcut": True}):
        a, c = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        a.sendall(json.dumps(msg).encode() + b"\n")
        b.handle(c)
        assert json.loads(a.recv(100)) == {"status": "refused"}
    assert not b.latched() and b.beat_at is None and not (tmp_path / "brake.json").exists()


def test_a4_the_brake_socket_leaves_the_runner_connected(tmp_path):
    hub = H.Hub(ME, b"pub", state_dir=tmp_path)
    b = H.Brake(ME, tmp_path, on_brake=hub.brake)
    a = _runner(hub)
    for msg in ({"op": "heartbeat", "shortcut": True}, {"op": "status"}, {"op": "brake", "source": "keys"}):
        x, y = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        x.sendall(json.dumps(msg).encode() + b"\n")
        b.handle(y)
        assert json.loads(x.recv(100))["status"] == "ok"
    assert b.latched() and hub.conn is not None
    a.settimeout(0.2)
    with pytest.raises(socket.timeout):                # not closed: nothing pushed it away
        a.recv(10)
    assert hub.deliver(b'{"number": 4}', b"s", b"{}")  # root's gate holds the latch; the hub still delivers
    assert _receive(a)[0] == b"run\n"


# ---- A5 (R6c): one run at a time -------------------------------------------------------------------------------------
def test_a5_busy_closes_when_the_runner_says_done_or_drops_or_after_run_s(tmp_path):
    now = [1000.0]
    hub = H.Hub(ME, b"pub", clock=lambda: now[0], state_dir=tmp_path)
    a = _runner(hub)
    assert hub.deliver(b'{"number": 1}', b"s", b"{}") and hub.busy_now() == 1
    assert hub.deliver(b'{"number": 2}', b"s", b"{}") is False                    # busy
    _receive(a)
    a.sendall(b'{"number": 1, "state": "done"}\n')
    assert _until(lambda: hub.busy_now() is None)
    assert hub.deliver(b'{"number": 3}', b"s", b"{}")
    a.close()                                                                       # the runner falls mid-run
    assert _until(lambda: hub.busy_now() is None) and hub.state(3)["state"] == "stopped"
    a = _runner(hub)
    assert hub.deliver(b'{"number": 5}', b"s", b"{}")                              # the request after passes
    assert H.Hub(ME, b"pub", clock=lambda: now[0], state_dir=tmp_path).busy_now() == 5   # on disk, a restart
    now[0] += H.RUN_S + 1
    assert hub.busy_now() is None and hub.deliver(b'{"number": 6}', b"s", b"{}")
    (tmp_path / "busy.json").write_text("{not json")
    assert H.Hub(ME, b"pub", state_dir=tmp_path).busy_now() == -1                  # unreadable: busy, until RUN_S


def test_a5_the_service_answers_busy(world):
    v, phone, hub = world["make"](), world["phone"], H.Hub(ME, b"pub")
    v.gate = lambda t: world["brake"].why_not(t) or ("busy: a run is going on" if hub.busy_now() is not None else None)
    a = _runner(hub)
    r = v.request(ME, KCALC, {"espressione": "1"}, "desktop")["r"]
    line = json.dumps({"op": "answer", "number": json.loads(r)["number"], "rho": _rho(phone, r).hex()}).encode()
    assert S.serve(v, ME, line, hub)["status"] == "delivered"
    assert v.request(ME, KCALC, {"espressione": "2"}, "desktop")["why"] == "busy: a run is going on"
    a.close()


# ---- A6 (N2): the latch on disk --------------------------------------------------------------------------------------
def test_a6_the_latch_survives_restarts_and_the_trust_list_and_lifts_only_by_rearm(tmp_path):
    sys.path.insert(0, str(CORE / "script"))
    import sys_root_desk_trust as T
    H.Brake(ME, tmp_path / "state").pull("keys")
    assert [H.Brake(ME, tmp_path / "state").latched() for _ in range(3)] == [True] * 3
    before = (tmp_path / "state" / "brake.json").read_bytes()
    key = Ed25519PrivateKey.generate()
    from types import SimpleNamespace
    from aurora import sys_ethics
    eth = SimpleNamespace(owner_public_key=lambda: (key.public_key().public_bytes_raw().hex(), ""),
                          _verify=sys_ethics._verify)

    def write(path, data, mode, owner=None):
        path.write_bytes(data)
        os.chmod(path, mode)
    (tmp_path / "etc").mkdir()
    T.trust(write, CORE.parents[1], KCALC, 3, eth, key, tmp_path / "etc", tmp_path / "public")     # «Rendi fidata»
    assert (tmp_path / "state" / "brake.json").read_bytes() == before and H.Brake(ME, tmp_path / "state").latched()
    assert T.rearm(write, tmp_path / "state") and not H.Brake(ME, tmp_path / "state").latched()
    (tmp_path / "state" / "brake.json").write_text("garbage")
    assert H.Brake(ME, tmp_path / "state").latched()                              # unreadable = pulled
    assert T.rearm(write, tmp_path / "nothing") is False


def test_a6_target_on_and_off_keeps_the_virtual_desktop(tmp_path):
    sys.path.insert(0, str(CORE / "script"))
    import sys_root_desk_trust as T
    (tmp_path / "verifier.json").write_text(json.dumps({"aurora_uid": 1, "home": "/h"}))

    def write(path, data, mode, owner=None):
        path.write_bytes(data)
    assert T.target(write, "desktop", True, tmp_path) == ["desktop", "virtual"]
    assert T.target(write, "desktop", False, tmp_path) == ["virtual"]
    with pytest.raises(T.Refused):
        T.target(write, "virtual", False, tmp_path)


# ---- A7 (N3): the heartbeat, and both checks again at delivery ---------------------------------------------------------
def test_a7_no_or_old_heartbeat_or_no_shortcut_refuses_the_desktop(world):
    now, v = world["now"], world["make"]()
    cases = []
    for setup in (lambda b: setattr(b, "beat_at", None), lambda b: setattr(b, "beat_at", now[0] - H.HEARTBEAT_S - 1),
                  lambda b: b.heartbeat(False)):
        b = world["brake"]
        b.heartbeat(True)
        setup(b)
        cases.append([v.request(ME, KCALC, {"espressione": e}, "desktop")["status"] for e in ("1", "2", "3")])
    assert cases == [["refused"] * 3] * 3
    assert v.request(ME, KCALC, {"espressione": "1"}, "virtual")["status"] == "approve"    # the virtual one: no brake
    world["brake"].heartbeat(True)
    world["brake"].pull("tray")
    assert "brake is pulled" in v.request(ME, KCALC, {"espressione": "1"}, "virtual")["why"]  # latched: nothing


def test_a7_heartbeat_or_latch_changed_after_the_approval_is_not_delivered(world):
    v, phone, b, now = world["make"](), world["phone"], world["brake"], world["now"]
    hub = H.Hub(ME, b"pub")
    a = _runner(hub)
    results = []
    for spoil in (lambda: setattr(b, "beat_at", now[0] - 60), lambda: b.pull("keys")):
        b.heartbeat(True)
        r = v.request(ME, KCALC, {"espressione": "6*7"}, "desktop")["r"]
        n = json.loads(r)["number"]
        spoil()
        results.append(S.serve(v, ME, json.dumps({"op": "answer", "number": n, "rho": _rho(phone, r).hex()}).encode(),
                               hub)["status"])                                    # caught at the answer itself
    assert results == ["refused", "refused"]
    (world["tmp"] / "state" / "brake.json").write_text('{"latched": false}')
    results = []
    for spoil in (lambda: setattr(b, "beat_at", now[0] - 60), lambda: b.pull("keys")):
        b.heartbeat(True)
        (world["tmp"] / "state" / "brake.json").write_text('{"latched": false}')
        r = v.request(ME, KCALC, {"espressione": "6*7"}, "desktop")["r"]
        out = v.answer(ME, json.loads(r)["number"], _rho(phone, r))
        spoil()                                         # between the answer and the very delivery
        results.append(S._deliver(v, hub, out, out["number"])[0])
    assert results == [False, False] and hub.busy_now() is None
    a.close()


# ---- A8: the brake's descriptor --------------------------------------------------------------------------------------
def test_a8_the_descriptor_is_armed_after_the_brake_the_end_or_the_drop(tmp_path):
    assert M.brake_armed(-1) and R.brake_armed(10_000) and M.brake_armed(10_000)  # no descriptor: STOP
    hub = H.Hub(ME, b"pub", state_dir=tmp_path)
    for end in ("brake", "done", "drop"):
        a = _runner(hub)
        assert hub.deliver(json.dumps({"number": 9}).encode(), b"s", b"{}")
        _msg, (memfd, rd) = _receive(a)
        os.close(memfd)
        assert not M.brake_armed(rd) and not R.brake_armed(rd)
        if end == "brake":
            hub.brake()
            hub._end(9)
        elif end == "done":
            a.sendall(b'{"number": 9, "state": "done"}\n')
        else:
            a.close()
        assert _until(lambda: M.brake_armed(rd)) and R.brake_armed(rd)
        os.close(rd)
        if end != "drop":
            a.close()
        assert _until(lambda: hub.busy_now() is None)


# ---- A9: the runner's register ---------------------------------------------------------------------------------------
def test_a9_the_same_number_runs_once_even_after_a_restart(tmp_path):
    proc = (LIB / "linux" / "kcalc" / "calcola.json").read_bytes()
    reg = R.Register(tmp_path / "executed.json")
    fd = _delivery(proc, number=41)
    R.check(fd, ROOT.public_key(), register=reg)
    with pytest.raises(R.Refused, match="already"):
        R.check(fd, ROOT.public_key(), register=reg)
    with pytest.raises(R.Refused, match="already"):
        R.check(fd, ROOT.public_key(), register=R.Register(tmp_path / "executed.json"))   # the runner restarted
    os.close(fd)


def test_the_units_and_files_of_part_a():
    sys.path.insert(0, str(CORE / "script"))
    import sys_root_desk as D
    from aurora import sys_ethics
    assert "Sockets=aurora-desk-verifier.socket aurora-desk-runner.socket aurora-desk-brake.socket" in D.VERIFIER_SERVICE
    sock = D.brake_socket("og")
    assert "ListenStream=/run/aurora-desk/brake.sock" in sock and "FileDescriptorName=brake" in sock \
        and "SocketGroup=og" in sock and "SocketMode=0660" in sock
    assert "sys/core/script/sys_root_desk_units.py" in sys_ethics.PROTECTED
    src = Path(S.__file__).read_text(encoding="utf-8")
    assert 'socks["brake"].accept()' in src and "on_brake=hub.brake" in src
    assert threading  # noqa: B018 — the hub's readers are threads (imported for the waits above)


def test_review6_an_unknown_target_is_off_never_waved_through(tmp_path):
    b = H.Brake(ME, tmp_path / "state")
    assert b.why_not("virtual") is None
    assert "unknown target" in b.why_not("real")
    assert "unknown target" in b.why_not("")


def test_n178_root_lists_the_programs_for_free_plans_real_root_owned_no_browsers(tmp_path):
    sys.path.insert(0, str(CORE / "script"))
    import sys_root_desk_trust as T

    def write(path, data, mode, owner=None):
        path.write_bytes(data)
    etc = tmp_path / "etc"
    etc.mkdir()
    with pytest.raises(T.Refused, match="pair"):
        T.apps(write, "list", etc=etc)
    (etc / "verifier.json").write_text(json.dumps({"targets": ["virtual"]}))
    assert T.apps(write, "list", etc=etc) == []
    sh = os.path.realpath("/usr/bin/env")                                 # a root-owned program on every system
    if os.stat(sh).st_uid != 0 or os.stat(tmp_path).st_uid == 0:          # a cage that maps the owners (the change's
        pytest.skip("owners remapped here (a caged run): root-owned cannot be told")   # live tests): the rest needs them
    assert T.apps(write, "add", sh, etc=etc) == [sh]
    assert json.loads((etc / "verifier.json").read_text())["plan_apps"] == [sh]
    with pytest.raises(T.Refused, match="real absolute"):
        T.apps(write, "add", "kate", etc=etc)
    mine = tmp_path / "prog"
    mine.write_text("#!/bin/sh\n")
    mine.chmod(0o755)
    with pytest.raises(T.Refused, match="root-owned"):
        T.apps(write, "add", str(mine), etc=etc)
    if os.path.exists("/usr/bin/firefox") and os.path.realpath("/usr/bin/firefox") == "/usr/bin/firefox":
        with pytest.raises(T.Refused, match="browsers"):
            T.apps(write, "add", "/usr/bin/firefox", etc=etc)
    assert T.apps(write, "remove", sh, etc=etc) == []
