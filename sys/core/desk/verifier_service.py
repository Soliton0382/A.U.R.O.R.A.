# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 stage 2: the verifier behind root's socket (aurora-desk-verifier.socket → this service, from root's signed copy).

systemd holds the socket, /run/aurora-desk/verifier.sock, 0660 root:aurora, and hands it over (LISTEN_FDS); the service
runs with no network, a read-only system and only CAP_DAC_READ_SEARCH (it looks at the owner's paths, never writes
them). One connection = one line of JSON in, one line out, then closed; who asks is the kernel's word (SO_PEERCRED),
never the message's. The procedures' signed hashes are read again at every request from root's copy of the owner's
signature (MANIFEST.json, its code_signature checked with the owner's key): a signature the owner makes later counts
at once, a broken one refuses everything.

    {"op": "request", "id": "gen:linux/kate/scrivi-e-salva", "values": {...}}
        → {"status": "refused", "why"} | {"status": "trusted", "sha256"} | {"status": "approve", "r", "sig", "number"}
    {"op": "answer", "number": n, "rho": "<hex>"}  → {"status": "refused", "why"} | {"status": "run", "sha256"}
The procedure's bytes are handed to the runner (stage 3), never back to the caller; here only their sha256.
N157 4b (a): a request may name its «target» (virtual by default) inside the machine's ceiling; the brake's latch, the
heartbeat and busy are asked again at delivery (N3): «not_delivered» with why. A third socket, brake.sock (the owner's
uid), carries Aurora Desktop's heartbeat and brake (runner_hub.Brake).
"""
from __future__ import annotations

import hashlib
import json
import os
import socket
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))
from desk import verifier as V  # noqa: E402

MAX_LINE = 64 * 1024
TIMEOUT_S = 5
LIB = HERE.parents[3]                                   # root's copy: /usr/local/lib/aurora
VIRTUAL_DIR = ".local/state/aurora-desk/virtual"         # N157 4a: what a procedure may write on the virtual desktop
MAX_THREADS = 8                                          # under the unit's TasksMax=16
ETC = Path("/etc/aurora/desk")
STATE = Path("/var/lib/aurora-desk")
PUBLIC = Path("/var/lib/aurora-desk-public")              # readable by all, written by root alone
LOGS = Path("/var/log/aurora-desk")


def peer_uid(conn: socket.socket) -> int:
    """The asking process's uid, the kernel's word. Linux: SO_PEERCRED. macOS: LOCAL_PEERCRED (struct xucred, version 0;
    C824: SO_PEERCRED is not there, every test failed on the Mac port). Anywhere else OSError: nobody is served."""
    if hasattr(socket, "SO_PEERCRED"):
        creds = conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
        return struct.unpack("3i", creds)[1]
    if sys.platform == "darwin":
        creds = conn.getsockopt(0, getattr(socket, "LOCAL_PEERCRED", 1), 76)   # SOL_LOCAL; sizeof(struct xucred)
        version, uid = struct.unpack("Ii", creds[:8])
        if version == 0:
            return uid
    raise OSError("this system does not say who is on the other end of the socket")


def read_line(conn: socket.socket, deadline: float | None = None) -> bytes | None:
    """The request's one line; None when it is longer than MAX_LINE (never read further). `deadline` (monotonic): the
    whole line within it, not each piece (review of 1 Dec: a byte every 4 s held the only loop for days)."""
    import time
    buf = b""
    while b"\n" not in buf:
        if deadline is not None:
            left = deadline - time.monotonic()
            if left <= 0:
                raise socket.timeout("the request took too long")
            conn.settimeout(left)
        chunk = conn.recv(4096)
        if not chunk:
            break
        buf += chunk
        if len(buf) > MAX_LINE:
            return None
    return buf.split(b"\n", 1)[0]


def _deliver(v: V.Verifier, hub, out: dict, number: int) -> tuple[bool, str | None]:
    """N3: the gate asked again at the very delivery (the approval may come 120 s after the request)."""
    rec, sig = out["record"]
    why = v.gate(json.loads(rec).get("target")) if v.gate is not None else None
    sent = why is None and hub is not None and hub.deliver(rec, sig, out["procedure"])
    if not sent and why is None and hub is not None and hub.busy_now() is not None:
        why = "busy: a run is going on"
    v._log("delivered" if sent else "not_delivered", number=number, **({"why": why} if why else {}))
    return bool(sent), why


def serve(v: V.Verifier, uid: int, line: bytes | None, hub=None) -> dict:
    """One request → its answer. Never raises: a malformed one is answered, logged and forgotten."""
    def bad(why: str) -> dict:
        v._log("malformed", uid=uid, why=why)
        return {"status": "error", "why": why}
    if line is None:
        return bad(f"longer than {MAX_LINE} bytes")
    try:
        msg = json.loads(line)
    except ValueError:
        return bad("not JSON")
    if not isinstance(msg, dict):
        return bad("not an object")
    op = msg.get("op")
    if op == "hello":                                    # N157 3b: what Aurora carries to the phone at pairing — public
        from cryptography.hazmat.primitives import serialization
        import base64
        der = v.key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        return {"status": "ok", "install": str(getattr(v, "install", "")), "pub": base64.b64encode(der).decode(),
                "paired": v.app_key is not None}
    if op == "request":
        if not isinstance(msg.get("id"), str) or not isinstance(msg.get("values"), dict) \
                or not isinstance(msg.get("target", "virtual"), str):
            return bad("request: id (text), values (object), target (text, optional)")
        out = v.request(uid, msg["id"], msg["values"], msg.get("target", "virtual"))
        if out["status"] == "approve":
            return {"status": "approve", "r": out["r"].decode("utf-8"), "sig": out["sig"].hex(),
                    "number": json.loads(out["r"])["number"]}
        if out["status"] == "trusted":                 # N157 4a: a trusted run goes to the runner too, with its record
            sent, why = _deliver(v, hub, out, out["number"])
            return {"status": "trusted", "sha256": hashlib.sha256(out["procedure"]).hexdigest(),
                    "number": out["number"], "delivered": sent, **({"why": why} if why else {})}
        return out
    if op == "answer":
        n, rho = msg.get("number"), msg.get("rho")
        if not isinstance(n, int) or isinstance(n, bool) or not isinstance(rho, str):
            return bad("answer: number (integer) and rho (hex)")
        try:
            rb = bytes.fromhex(rho)
        except ValueError:
            return bad("answer: rho is not hex")
        out = v.answer(uid, n, rb)
        if out["status"] == "run":                     # review 4.2: «delivered» or not, never just «run»
            sent, why = _deliver(v, hub, out, n)
            return {"status": "delivered" if sent else "not_delivered", "number": n,
                    "sha256": hashlib.sha256(out["procedure"]).hexdigest(), **({"why": why} if why else {})}
        return out
    if op == "status":                                   # what the runner reported, filtered (runner_hub.clean)
        n = msg.get("number")
        if not isinstance(n, int) or isinstance(n, bool):
            return bad("status: number (integer)")
        return hub.state(n) if hub is not None else {"status": "unknown"}
    return bad("op: hello, request, answer or status")


def handle(v: V.Verifier, conn: socket.socket, hub=None) -> None:
    import time
    conn.settimeout(TIMEOUT_S)
    try:
        uid = peer_uid(conn)
        if uid != v.uid:                                 # refused before a byte is read; logged (rate-capped)
            v._log("refused", uid=uid, why="only Aurora's user asks")
            conn.sendall(json.dumps({"status": "refused", "why": "only Aurora's user asks"}).encode() + b"\n")
            return
        try:
            reply = serve(v, uid, read_line(conn, time.monotonic() + TIMEOUT_S), hub)
        except (OSError, socket.timeout):
            raise
        except Exception as e:                          # noqa: BLE001 — one bad request never stops the verifier
            v._log("error", uid=uid, why=f"{type(e).__name__}"[:80])
            reply = {"status": "error", "why": "internal"}
        conn.sendall(json.dumps(reply, ensure_ascii=False).encode() + b"\n")
    except (OSError, socket.timeout):
        pass
    finally:
        conn.close()


# ---- the real service ---------------------------------------------------------------------------------------------

def signed_code(lib: Path = LIB) -> dict:
    """The owner's signed code list from root's copy, or {} (everything refused) when its signature does not hold."""
    sys.path.insert(0, str(lib / "sys" / "core"))
    from aurora import sys_ethics
    public_hex, _ = sys_ethics.owner_public_key()
    try:
        m = json.loads((lib / sys_ethics.MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    code = m.get("code") or {}
    return code if public_hex and sys_ethics._verify(sys_ethics._canonical(code), m.get("code_signature", ""), public_hex) else {}


def build(etc: Path = ETC, lib: Path = LIB, state: Path = STATE, logs: Path = LOGS) -> V.Verifier:
    from cryptography.hazmat.primitives import serialization
    conf = json.loads((etc / "verifier.json").read_text(encoding="utf-8"))
    key = serialization.load_pem_private_key((etc / "verifier_key.pem").read_bytes(), password=None)
    app = etc / "app_key.pem"
    app_key = serialization.load_pem_public_key(app.read_bytes()) if app.is_file() else None
    trust_f = etc / "trust.json"
    trust = json.loads(trust_f.read_text(encoding="utf-8")) if trust_f.is_file() else {}
    owner_hex = ""
    if trust:
        sys.path.insert(0, str(lib / "sys" / "core"))
        from aurora import sys_ethics
        owner_hex, _ = sys_ethics.owner_public_key()
    home = Path(conf["home"])
    # review 5, point 5: on the virtual desktop the procedures write only in its own folder, never the real Documenti
    allowed_by = {"virtual": [home / VIRTUAL_DIR], "desktop": [Path(a) for a in conf.get("allowed", [])]}
    targets = [t for t in conf.get("targets", ["virtual"]) if t in V.TARGETS] or ["virtual"]   # N157 4b: the ceiling
    v = V.Verifier(library=lib / "sys" / "core" / "desk" / "library", signed=signed_code(lib), key=key,
                   aurora_uid=int(conf["aurora_uid"]), home=home, allowed=allowed_by["virtual"],
                   log_path=logs / "verifier.log", app_key=app_key, trust=trust, owner_public_hex=owner_hex,
                   counts_path=state / "counts.json", target="virtual", targets=targets, allowed_by=allowed_by)
    v.owner_uid = int(conf.get("owner_uid", home.stat().st_uid))
    v.personal = PUBLIC / "users" / str(v.owner_uid)           # the owner's approved ones (aurora-root desk approve)
    v.install = conf.get("install_id", "")
    return v


def listeners(env: dict) -> dict[str, socket.socket]:
    """systemd's sockets by name (LISTEN_FDNAMES): «verifier» (aurora asks), «runner» (the owner's runner), «brake»
    (Aurora Desktop's heartbeat and brake, N157 4b)."""
    if env.get("LISTEN_PID") != str(os.getpid()):
        return {}
    n = int(env.get("LISTEN_FDS", "0") or 0)
    names = (env.get("LISTEN_FDNAMES") or "").split(":")
    out = {}
    for i in range(n):
        name = names[i] if i < len(names) and names[i] else ("verifier" if i == 0 else f"fd{i}")
        out[name] = socket.socket(fileno=3 + i)
    return out


def main() -> int:
    import threading
    from cryptography.hazmat.primitives import serialization
    socks = listeners(dict(os.environ))
    if "verifier" not in socks:
        print("aurora-desk-verifier: started without its socket (systemd's aurora-desk-verifier.socket)", file=sys.stderr)
        return 1
    v = build()
    from desk import runner_hub
    pub = v.key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    hub = runner_hub.Hub(v.owner_uid, pub, log=v._log, state_dir=STATE)
    brake = runner_hub.Brake(v.owner_uid, STATE, log=v._log, on_brake=hub.brake)
    v.gate = lambda target: brake.why_not(target) or (
        "busy: a run is going on" if hub.busy_now() is not None else None)
    if "brake" in socks:                                 # N1: its own socket; without it the real desktop stays off
        brake_slots = threading.BoundedSemaphore(4)

        def braking():
            while True:
                conn, _ = socks["brake"].accept()
                brake_slots.acquire()                    # waits (≤ 2 s each), never drops: a brake is never lost

                def one_brake(c=conn):
                    try:
                        brake.handle(c)
                    finally:
                        brake_slots.release()
                threading.Thread(target=one_brake, daemon=True).start()
        threading.Thread(target=braking, daemon=True).start()
    if "runner" in socks:
        def runners():
            while True:
                conn, _ = socks["runner"].accept()
                hub.attach(conn)
        threading.Thread(target=runners, daemon=True).start()
    slots = threading.BoundedSemaphore(MAX_THREADS)

    def one(conn):
        try:
            handle(v, conn, hub)
        finally:
            slots.release()
    while True:
        conn, _ = socks["verifier"].accept()
        v.signed = signed_code()                        # the owner's latest signature, at every request
        slots.acquire()
        threading.Thread(target=one, args=(conn,), daemon=True).start()


if __name__ == "__main__":
    raise SystemExit(main())
