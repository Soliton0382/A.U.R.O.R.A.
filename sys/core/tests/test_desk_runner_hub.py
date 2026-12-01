# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 stage 4a (PRED_N157_RUN 616c1a67: E1 root's side, E1b, N1, N3, E3 filtering): root hands a run to the owner's
runner over the runner's own connection as a sealed memfd; only the owner's uid, only the latest runner; 50 parallel
answers with the same ρ deliver once. Invented keys and folders; socketpairs for the kernel's word."""
import fcntl
import hashlib
import json
import os
import shutil
import socket
import struct
import threading
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from desk import runner_hub as H, verifier as V, verifier_service as S

ME = os.getuid()
LIB = Path(__file__).resolve().parents[1] / "desk" / "library"


def _runner(hub):
    a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    assert hub.attach(b)
    hello = json.loads(a.recv(4096).split(b"\n")[0])
    return a, hello


def _receive(a):
    msg, anc, _, _ = a.recvmsg(16, socket.CMSG_SPACE(4))
    fd = struct.unpack("i", anc[0][2][:4])[0]
    return msg, fd


def test_a_run_reaches_only_the_owner_s_latest_runner_sealed():
    hub = H.Hub(ME, b"pub")
    assert hub.deliver(b'{"number": 1}', b"s", b"{}") is False             # E1b: no runner, nothing delivered
    old, hello = _runner(hub)
    assert hello["type"] == "hello"
    new, _ = _runner(hub)                                                    # N3: the latest one wins
    assert old.recv(10) == b""                                               # the old connection closed
    assert hub.deliver(b'{"number": 7}', b"\x01\x02", b'{"steps": []}')
    msg, fd = _receive(new)
    seals = fcntl.fcntl(fd, fcntl.F_GET_SEALS)
    want = fcntl.F_SEAL_WRITE | fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL
    assert msg == b"run\n" and seals & want == want
    body = json.loads(os.read(fd, 1 << 16))
    assert body == {"record": '{"number": 7}', "sig": "0102", "procedure": '{"steps": []}'}
    with pytest.raises(OSError):
        os.write(fd, b"x")                                                   # sealed: nobody changes it
    os.close(fd)


def test_another_uid_is_refused_before_a_byte():
    hub = H.Hub(ME + 1, b"pub")
    a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    assert hub.attach(b) is False and a.recv(10) == b""


def test_progress_is_kept_only_for_runs_root_handed_over_and_filtered():
    hub = H.Hub(ME, b"pub")
    a, _ = _runner(hub)
    hub.deliver(b'{"number": 5}', b"s", b"{}")
    _receive(a)
    a.sendall(json.dumps({"number": 5, "step": 2, "of": 4, "name": "x‮" * 300, "state": "running",
                          "evil": "ignore"}).encode() + b"\n")
    a.sendall(json.dumps({"number": 99, "step": 1, "state": "done"}).encode() + b"\n")   # never handed over
    for _ in range(200):
        st = hub.state(5)
        if st.get("step") == 2:
            break
        threading.Event().wait(0.01)
    assert st["step"] == 2 and st["of"] == 4 and len(st["name"]) <= 200 and "‮" not in st["name"]
    assert "evil" not in st and hub.state(99) == {"status": "unknown"}


@pytest.fixture
def verifier(tmp_path):
    lib = tmp_path / "library"
    shutil.copytree(LIB, lib)
    (tmp_path / "home" / "Documenti").mkdir(parents=True)
    key, phone = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    signed = {"sys/core/desk/library/" + str(p.relative_to(lib)): hashlib.sha256(p.read_bytes()).hexdigest()
              for p in lib.rglob("*.json")}
    v = V.Verifier(library=lib, signed=signed, key=key, aurora_uid=ME, home=tmp_path / "home",
                   allowed=[tmp_path / "home" / "Documenti"], log_path=tmp_path / "root" / "verifier.log",
                   app_key=phone.public_key())
    return v, key, phone


def test_n1_fifty_parallel_answers_deliver_once(verifier):
    v, key, phone = verifier
    hub = H.Hub(ME, b"pub")
    a, _ = _runner(hub)
    out = v.request(ME, "gen:linux/kcalc/calcola", {"espressione": "6*7"})
    number = json.loads(out["r"])["number"]
    rho = phone.sign(out["r"], ec.ECDSA(hashes.SHA256())).hex()
    line = json.dumps({"op": "answer", "number": number, "rho": rho}).encode()
    results, start = [], threading.Barrier(50)

    def one():
        start.wait()
        results.append(S.serve(v, ME, line, hub)["status"])
    threads = [threading.Thread(target=one) for _ in range(50)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count("delivered") == 1 and results.count("refused") == 49


def test_r_and_the_record_carry_their_type_and_target(verifier):
    v, key, _ = verifier
    out = v.request(ME, "gen:linux/kcalc/calcola", {"espressione": "1"})
    r = json.loads(out["r"])
    assert r["type"] == "r" and r["target"] == "virtual"
    rec, sig = v.record(r["number"], r["procedure"], r["sha256"], r["values"])
    d = json.loads(rec)
    assert d["type"] == "record" and d["target"] == "virtual" and d["sha256"] == r["sha256"]
    key.public_key().verify(sig, rec, ec.ECDSA(hashes.SHA256()))


def test_the_service_names_its_two_sockets():
    socks = S.listeners({"LISTEN_PID": str(os.getpid()), "LISTEN_FDS": "0"})
    assert socks == {}
    src = (Path(S.__file__)).read_text(encoding="utf-8")
    assert 'socks["runner"].accept()' in src and "BoundedSemaphore(MAX_THREADS)" in src


def test_the_new_file_is_protected():
    from aurora import sys_ethics
    assert "sys/core/desk/runner_hub.py" in sys_ethics.PROTECTED
