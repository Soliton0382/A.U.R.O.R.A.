# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 stage 4a: root's side of the handoff to the owner's runner (review 4.2: the runner calls root, not the reverse).

The runner (the owner's user unit, desk/runner.py) connects to /run/aurora-desk/runner.sock (0660 root:<the owner's
group>, held by systemd). Root serves only the owner's uid (SO_PEERCRED, before a byte) and only the latest connection
(review 5 N3). A run is handed over as a sealed memfd (write, grow, shrink and further seals forbidden) holding the
record root signed, the signature and the procedure's bytes: the runner checks the seals and the hash; nothing goes
through Aurora. The runner reports its progress on the same connection; Aurora asks it with `op: status` (bounded,
filtered: review 5 N6).

N157 4b part (a) (design draft 2, N1–N3; PRED_N157_4Ba 13a51308): one run at a time (`busy`, on disk, closed when the
runner says done/stopped, when it disconnects, or after RUN_S); with every run a pipe's read end beside the memfd —
root keeps the write end and closes it at the brake, at the run's end or when the runner drops, so lib_run sees «brake
armed» by a non-blocking read (EOF) before every action; the brake's latch on disk (Brake), pulled from brake.sock by
the owner's uid only, never from verifier.sock (Aurora could fake it) nor runner.sock (it keeps the latest connection
only); Aurora Desktop's heartbeat on the same socket says its global shortcut is registered.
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
RUN_S = 300                                              # the runner's own limit (runner.RUN_S): busy closes by then
HEARTBEAT_S = 15                                         # beats every 5 s: three periods, two lost beats tolerated
BRAKE_LINE = 1024


def _save(path, obj: dict) -> None:
    """Root's small state file, atomic (as counts.json): written whole or not at all."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(obj, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _load(path) -> dict | None:
    """None: no file. Raises ValueError when it is there but does not read (the caller decides how to fail closed)."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return None
    except OSError as e:
        raise ValueError(str(e)) from None
    with os.fdopen(fd, "rb") as f:
        d = json.loads(f.read(4096))
    if not isinstance(d, dict):
        raise ValueError("not an object")
    return d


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
    def __init__(self, owner_uid: int, public_spki: bytes, log=lambda *a, **k: None, clock=time.time,
                 state_dir=None):
        self.owner_uid, self.pub, self.log, self.clock = owner_uid, public_spki, log, clock
        self.lock = threading.Lock()
        self.conn: socket.socket | None = None
        self.status: dict[int, dict] = {}
        self.brake_w: dict[int, int] = {}                # run number → the write end root holds (N3)
        from pathlib import Path
        self.busy_path = Path(state_dir) / "busy.json" if state_dir else None
        self.busy: dict | None = None
        if self.busy_path is not None:                   # after a restart: until RUN_S from its start (an orphan
            try:                                         # lib_run may still be going), unless it reads wrong
                d = _load(self.busy_path)
                if d and isinstance(d.get("number"), int) and isinstance(d.get("since"), (int, float)):
                    self.busy = {"number": d["number"], "since": float(d["since"])}
            except ValueError:
                self.busy = {"number": -1, "since": self.clock()}

    # ---- one run at a time (N3) ---------------------------------------------------------------------------------
    def _busy_now(self) -> int | None:
        if self.busy is not None and self.clock() - self.busy["since"] > RUN_S:
            self.log("busy_closed", number=self.busy["number"], why="RUN_S")
            self._set_busy(None)
        return None if self.busy is None else self.busy["number"]

    def busy_now(self) -> int | None:
        """The run going on now (its number), or None."""
        with self.lock:
            return self._busy_now()

    def _set_busy(self, number: int | None) -> None:
        self.busy = None if number is None else {"number": number, "since": self.clock()}
        if self.busy_path is not None:
            _save(self.busy_path, self.busy or {})

    def _end(self, number: int | None = None) -> None:
        """A run ended (or all of them, None): its brake end closed, busy closed when it was that run."""
        for n in [n for n in self.brake_w if number is None or n == number]:
            try:
                os.close(self.brake_w.pop(n))
            except OSError:
                pass
        if self.busy is not None and (number is None or self.busy["number"] == number):
            self._set_busy(None)

    def brake(self) -> None:
        """The brake (Brake.pull): every run's brake end closed now; what was running is said stopped."""
        with self.lock:
            for n in list(self.brake_w):
                if self.status.get(n, {}).get("state") == "running":
                    self._put(n, {"state": "stopped", "why": "fermata col freno"})
            for n in list(self.brake_w):
                try:
                    os.close(self.brake_w.pop(n))
                except OSError:
                    pass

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
            if old is not None:                          # the runs of the runner pushed away are not going on
                for n, st in list(self.status.items()):
                    if n in self.brake_w and st.get("state") == "running":
                        self._put(n, {"state": "stopped", "why": "another runner connected"})
                self._end(None)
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
            if conn is None or self._busy_now() is not None:
                return False
            number = json.loads(record)["number"]
            fd = sealed(body)
            r, w = os.pipe2(os.O_CLOEXEC)
            try:
                conn.sendmsg([b"run\n"], [(socket.SOL_SOCKET, socket.SCM_RIGHTS, struct.pack("ii", fd, r))])
                self._put(number, {"state": "running", "step": 0})
                self.brake_w[number], w = w, -1
                self._set_busy(number)
                return True
            except OSError:
                self.conn = None
                return False
            finally:
                os.close(fd)
                os.close(r)
                if w != -1:
                    os.close(w)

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
                            st = clean(msg)
                            self._put(number, st)
                            if st["state"] in ("done", "stopped"):
                                self._end(number)
        except OSError:
            pass
        with self.lock:
            if self.conn is conn:
                self.conn = None
                for n, st in list(self.status.items()):    # the runner dropped: what it ran is not going on
                    if n in self.brake_w and st.get("state") == "running":
                        self._put(n, {"state": "stopped", "why": "the runner disconnected"})
                self._end(None)
                self.log("runner_dropped")

    def state(self, number: int) -> dict:
        with self.lock:
            st = self.status.get(number)
            return {"status": "unknown"} if st is None else {"status": "ok", **{k: v for k, v in st.items() if k != "at"}}


class Brake:
    """N157 4b (N1–N3): the brake's latch, on disk in root's state folder (a restart, «Rendi fidata» among them, never
    lifts it; unreadable = pulled), and Aurora Desktop's heartbeat (in memory: after a restart the next beat, ≤ 5 s).
    Lifted only by root's `aurora-root desk rearm` (from Aurora Desktop's window, pkexec), never from a socket."""

    def __init__(self, owner_uid: int, state_dir=None, log=lambda *a, **k: None, clock=time.time,
                 on_brake=lambda: None):
        from pathlib import Path
        self.owner_uid, self.log, self.clock, self.on_brake = owner_uid, log, clock, on_brake
        self.path = Path(state_dir) / "brake.json" if state_dir else None
        self.mem_latched = False                         # tests without a folder only
        self.beat_at: float | None = None
        self.beat_shortcut = False
        self.lock = threading.Lock()

    def latched(self) -> bool:
        if self.path is None:
            return self.mem_latched
        try:
            d = _load(self.path)
        except ValueError:
            return True                                  # never a brake lifted by an error
        return d is not None and d.get("latched") is not False

    def pull(self, source: str) -> None:
        with self.lock:
            if self.path is None:
                self.mem_latched = True
            else:
                _save(self.path, {"latched": True, "since": round(self.clock(), 3), "source": source[:20]})
        self.log("brake", source=source[:20])
        self.on_brake()

    def heartbeat(self, shortcut: bool) -> None:
        with self.lock:
            self.beat_at, self.beat_shortcut = self.clock(), bool(shortcut)

    def why_not(self, target: str) -> str | None:
        """None when a run for `target` may be asked and delivered now; else the reason, said to Aurora."""
        if self.latched():
            return "the brake is pulled: re-arm it from Aurora Desktop's window"
        if target != "desktop":
            return None
        with self.lock:
            at, ok = self.beat_at, self.beat_shortcut
        if at is None or self.clock() - at > HEARTBEAT_S:
            return "no recent heartbeat from Aurora Desktop's brake: the real desktop is off"
        if not ok:
            return "the brake's shortcut is not registered: the real desktop is off"
        return None

    def handle(self, conn: socket.socket) -> None:
        """One line from brake.sock: {"op": "heartbeat", "shortcut": bool} | {"op": "brake", "source"} | {"op":
        "status"}. The owner's uid or nothing (SO_PEERCRED, before a byte is read)."""
        conn.settimeout(2)
        try:
            try:
                uid = peer_uid(conn)
            except OSError:
                return
            if uid != self.owner_uid:
                self.log("brake_refused", uid=uid)
                conn.sendall(b'{"status": "refused"}\n')
                return
            buf = b""
            while b"\n" not in buf and len(buf) <= BRAKE_LINE:
                chunk = conn.recv(256)
                if not chunk:
                    break
                buf += chunk
            try:
                msg = json.loads(buf.split(b"\n", 1)[0]) if len(buf) <= BRAKE_LINE else None
            except ValueError:
                msg = None
            op = msg.get("op") if isinstance(msg, dict) else None
            if op == "heartbeat":
                self.heartbeat(msg.get("shortcut") is True)
            elif op == "brake":
                self.pull(str(msg.get("source") or "brake.sock"))
            elif op != "status":
                conn.sendall(b'{"status": "error"}\n')
                return
            conn.sendall(json.dumps({"status": "ok", "latched": self.latched()}).encode() + b"\n")
        except OSError:
            pass
        finally:
            _drop(conn)
