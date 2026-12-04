# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 4b part (b) on the virtual desktop's bench: the whole round of a run on «the desktop» with invented keys — the
verifier (desk/verifier.py, a test key of its own, the real library), a fake phone (a test key), root's hub and brake
(desk/runner_hub.py) on sockets in the bench's runtime folder, and the runner (desk/runner.py's check and run, in a
process of its own: its process group stands for the unit's cgroup). Everything here is the real code but root's uid
check (the bench runs as one user) and systemd (brake_bench.py stands in).

    real_world.py runner SOCK PGID_FILE DISPLAY RUNS     the runner process (inside the bench only)"""
import hashlib
import json
import os
import socket
import struct
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402

from desk import runner as R, runner_hub as H, verifier as V, verifier_service as S  # noqa: E402
from desk.bench import guard  # noqa: E402

ME = os.getuid()
CORE = Path(__file__).resolve().parents[2]
LIB = CORE / "desk" / "library"
KCALC = "gen:linux/kcalc/calcola"


def _signed(lib: Path) -> dict:
    return {"sys/core/desk/library/" + str(p.relative_to(lib)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in lib.rglob("*.json")}


def _serve(path: Path, handle) -> socket.socket:
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.bind(str(path))
    s.listen(8)

    def loop():
        while True:
            try:
                c, _ = s.accept()
            except OSError:
                return
            threading.Thread(target=handle, args=(c,), daemon=True).start()
    threading.Thread(target=loop, daemon=True).start()
    return s


class World:
    """Root, the verifier and the phone of the bench; the runner and the brake connect to its sockets."""

    def __init__(self, base: Path, rt: Path):
        self.dir = base / "world"
        self.state = self.dir / "state"
        for d in (self.state, self.dir / "home" / "Documenti", self.dir / "root"):
            d.mkdir(parents=True, exist_ok=True)
        self.events = []                                  # root's log: (monotonic, what, fields)
        self.key, self.phone = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
        spki = self.key.public_key().public_bytes(serialization.Encoding.DER,
                                                  serialization.PublicFormat.SubjectPublicKeyInfo)
        self.hub = H.Hub(ME, spki, log=self._log, state_dir=self.state)
        self.brake = H.Brake(ME, self.state, log=self._log, on_brake=self.hub.brake)
        self.brake_sock, self.runner_sock = rt / "brake.sock", rt / "runner.sock"
        self._s1 = _serve(self.brake_sock, lambda c: self.brake.handle(c))
        self._s2 = _serve(self.runner_sock, lambda c: self.hub.attach(c))
        self.signed = _signed(LIB)
        self.v = self.make_verifier()

    def _log(self, what, **kw):
        self.events.append((time.monotonic(), what, kw))

    def make_verifier(self) -> V.Verifier:
        return V.Verifier(library=LIB, signed=self.signed, key=self.key, aurora_uid=ME, home=self.dir / "home",
                          allowed=[self.dir / "home" / "Documenti"], log_path=self.dir / "root" / "verifier.log",
                          app_key=self.phone.public_key(), targets=["virtual", "desktop"],
                          gate=lambda t: self.brake.why_not(t) or (
                              "busy: a run is going on" if self.hub.busy_now() is not None else None))

    def restart_verifier(self) -> None:
        """A verifier restart: new objects from the same state folder (the latch on disk, busy on disk)."""
        old = self.brake
        self.brake = H.Brake(ME, self.state, log=self._log, on_brake=self.hub.brake)
        self.brake.beat_at, self.brake.beat_shortcut = old.beat_at, old.beat_shortcut   # the next beat, ≤ 5 s
        self.v = self.make_verifier()

    def rearm(self) -> None:
        """What `aurora-root desk rearm` writes (sys_root_desk_trust.rearm)."""
        H._save(self.state / "brake.json", {"latched": False, "since": round(time.time(), 3), "source": "rearm"})

    def ask(self, expr: str, target: str = "desktop") -> dict:
        line = json.dumps({"op": "request", "id": KCALC, "values": {"espressione": expr}, "target": target}).encode()
        return S.serve(self.v, ME, line, self.hub)

    def answer(self, asked: dict) -> dict:
        rho = self.phone.sign(asked["r"].encode("utf-8"), ec.ECDSA(hashes.SHA256()))
        line = json.dumps({"op": "answer", "number": asked["number"], "rho": rho.hex()}).encode()
        return S.serve(self.v, ME, line, self.hub)

    def end(self, number: int, timeout: float = 90.0) -> dict:
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            st = self.hub.state(number)
            if st.get("state") in ("done", "stopped"):
                return st
            time.sleep(0.1)
        return {"state": "timeout"}

    def runner_attached(self) -> bool:
        return self.hub.conn is not None


def runner_main(sock: str, pgid_file: str, display: str, runs: str) -> int:
    """runner.serve without root's uid check: the same check() and run() for every delivery."""
    guard.check_env(dict(os.environ))
    Path(pgid_file).write_text(str(os.getpgid(0)))
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.connect(sock)
    f = s.makefile("rb")
    hello = json.loads(f.readline())
    import base64
    root_pub = serialization.load_der_public_key(base64.b64decode(hello["pub"]))

    def tell(msg):
        s.sendall(json.dumps(msg, ensure_ascii=False).encode() + b"\n")
    base = Path(runs)
    base.mkdir(parents=True, exist_ok=True)
    register = R.Register(base / "executed.json")
    import tempfile
    while True:
        msg, anc, _fl, _ = s.recvmsg(16, socket.CMSG_SPACE(8))
        if not msg:
            return 0
        fds = [fd for lvl, kind, d in anc if lvl == socket.SOL_SOCKET and kind == socket.SCM_RIGHTS
               for fd in struct.unpack(f"{len(d) // 4}i", d[:len(d) - len(d) % 4])]
        if msg != b"run\n" or len(fds) != 2:
            for fd in fds:
                os.close(fd)
            continue
        try:
            rec, raw = R.check(fds[0], root_pub, register=register)
        except (R.Refused, ValueError, KeyError, TypeError) as e:
            os.close(fds[1])
            if (n := R._number_of(fds[0])) is not None:
                tell({"number": n, "state": "stopped", "why": f"the runner refused: {e}"[:200]})
            continue
        finally:
            os.close(fds[0])
        try:
            R.run(rec, raw, tell, display, Path(tempfile.mkdtemp(prefix=f"run-{rec['number']}-", dir=base)), fds[1])
        finally:
            os.close(fds[1])


if __name__ == "__main__":
    if sys.argv[1] == "runner":
        sys.exit(runner_main(*sys.argv[2:6]))
    sys.exit("real_world.py runner SOCK PGID_FILE DISPLAY RUNS")
