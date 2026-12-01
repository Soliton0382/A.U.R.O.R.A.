# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 stage 4a: root's side of the handoff to the owner's runner (review 4.2: the runner calls root, not the reverse).

The runner (the owner's user unit, desk/runner.py) connects to /run/aurora-desk/runner.sock (0660 root:<the owner's
group>, held by systemd). Root serves only the owner's uid (SO_PEERCRED, before a byte) and only the latest connection
(review 5 N3). A run is handed over as a sealed memfd (write, grow, shrink and further seals forbidden) holding the
record root signed, the signature and the procedure's bytes: the runner checks the seals and the hash; nothing goes
through Aurora. The runner reports its progress on the same connection; Aurora asks it with `op: status` (bounded,
filtered: review 5 N6).
"""
from __future__ import annotations

import base64
import fcntl
import json
import os
import socket
import struct
import threading
import time

KEEP, KEEP_S = 20, 3600
FIELDS = {"step": int, "of": int, "name": str, "state": str, "read": str, "why": str}
STATES = ("running", "done", "stopped")


def peer_uid(conn: socket.socket) -> int:
    creds = conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
    return struct.unpack("3i", creds)[1]


def sealed(data: bytes) -> int:
    """A memfd with `data`, sealed against any change."""
    fd = os.memfd_create("aurora-desk-run", os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
    os.write(fd, data)
    fcntl.fcntl(fd, fcntl.F_ADD_SEALS, fcntl.F_SEAL_WRITE | fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL)
    os.lseek(fd, 0, os.SEEK_SET)
    return fd


def _drop(conn: socket.socket) -> None:
    for f in (lambda: conn.shutdown(socket.SHUT_RDWR), conn.close):
        try:
            f()
        except OSError:
            pass


def clean(msg: dict) -> dict:
    """A progress line as Aurora may see it: known fields only, short texts, printable."""
    out = {}
    for k, kind in FIELDS.items():
        v = msg.get(k)
        if isinstance(v, kind) and not isinstance(v, bool):
            if kind is str:
                v = "".join(c for c in v if c.isprintable())[:200]
            elif not 0 <= v <= 10_000:
                continue
            out[k] = v
    if out.get("state") not in STATES:
        out["state"] = "running"
    return out


class Hub:
    def __init__(self, owner_uid: int, public_spki: bytes, log=lambda *a, **k: None, clock=time.time):
        self.owner_uid, self.pub, self.log, self.clock = owner_uid, public_spki, log, clock
        self.lock = threading.Lock()
        self.conn: socket.socket | None = None
        self.status: dict[int, dict] = {}

    def attach(self, conn: socket.socket) -> bool:
        """A runner connects: the owner's uid or closed at once; it replaces the one before."""
        try:
            uid = peer_uid(conn)
        except OSError:
            _drop(conn)
            return False
        if uid != self.owner_uid:
            self.log("runner_refused", uid=uid)
            _drop(conn)
            return False
        hello = json.dumps({"type": "hello", "pub": base64.b64encode(self.pub).decode()}).encode() + b"\n"
        try:
            conn.sendall(hello)
        except OSError:
            conn.close()
            return False
        with self.lock:
            old, self.conn = self.conn, conn
        if old is not None:                              # shutdown first: a thread reading it keeps a bare
            _drop(old)                                   # close from reaching the other end
        self.log("runner_attached")
        threading.Thread(target=self._read, args=(conn,), daemon=True).start()
        return True

    def deliver(self, record: bytes, sig: bytes, procedure: bytes) -> bool:
        """One run to the runner attached now; False when none is (Aurora says «not delivered»)."""
        body = json.dumps({"record": record.decode("utf-8"), "sig": sig.hex(),
                           "procedure": procedure.decode("utf-8")}, ensure_ascii=False).encode()
        with self.lock:
            conn = self.conn
            if conn is None:
                return False
            fd = sealed(body)
            try:
                conn.sendmsg([b"run\n"], [(socket.SOL_SOCKET, socket.SCM_RIGHTS, struct.pack("i", fd))])
                number = json.loads(record)["number"]
                self._put(number, {"state": "running", "step": 0})
                return True
            except OSError:
                self.conn = None
                return False
            finally:
                os.close(fd)

    def _put(self, number: int, st: dict) -> None:
        now = self.clock()
        self.status[number] = {**st, "at": now}
        for n in [n for n, s in self.status.items() if now - s["at"] > KEEP_S]:
            self.status.pop(n, None)
        while len(self.status) > KEEP:
            self.status.pop(min(self.status, key=lambda n: self.status[n]["at"]), None)

    def _read(self, conn: socket.socket) -> None:
        buf = b""
        try:
            while True:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                buf += chunk
                if len(buf) > 65536:
                    break
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    try:
                        msg = json.loads(line)
                        number = int(msg["number"])
                    except (ValueError, KeyError, TypeError):
                        continue
                    with self.lock:
                        if number in self.status:      # only runs root handed over
                            self._put(number, clean(msg))
        except OSError:
            pass
        with self.lock:
            if self.conn is conn:
                self.conn = None

    def state(self, number: int) -> dict:
        with self.lock:
            st = self.status.get(number)
            return {"status": "unknown"} if st is None else {"status": "ok", **{k: v for k, v in st.items() if k != "at"}}
