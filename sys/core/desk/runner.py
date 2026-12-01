# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 stage 4a: the owner's runner (a user unit of his session, from root's signed copy).

It calls root (review 4.2): /run/aurora-desk/runner.sock, checks the other end is root (SO_PEERCRED uid 0), takes root's
key from its hello, and waits. A run arrives as a sealed memfd: the seals checked, the record's signature checked with
root's key, its type «record» (review 5 N2), the procedure's sha256 equal to the record's, the target one it can run.
Then the procedure runs on the virtual desktop drawn in a window of the owner's desktop (owner, 2 Dec: «vedere che apre
il programma e che fa le cose che ha imparato»; the real desktop is stage 4b), through the bench's runner (lib_run:
one step at a time, each step's anchor checked, a fresh instance of the program). Each step is told to root before it
is done; the end too («done» with what it read, or «stopped» and why). Closing the window stops it.
"""
from __future__ import annotations

import base64
import fcntl
import json
import os
import socket
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOCK = Path("/run/aurora-desk/runner.sock")
VIRTUAL_DIR = ".local/state/aurora-desk/virtual"     # what root lets a procedure write on the virtual desktop
SEALS = fcntl.F_SEAL_WRITE | fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL
MAX_BODY = 1 << 20
RUN_S = 300


class Refused(ValueError):
    """A delivery this runner does not run."""


def peer_uid(conn: socket.socket) -> int:
    creds = conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
    return struct.unpack("3i", creds)[1]


def check(fd: int, root_pub) -> tuple[dict, bytes]:
    """The record and the procedure's bytes of one delivery, or Refused."""
    import hashlib
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    try:                                                 # a tmpfs file answers F_GET_SEALS too: the kind first
        if not os.readlink(f"/proc/self/fd/{fd}").startswith("/memfd:"):
            raise Refused("not a memfd")
        seals = fcntl.fcntl(fd, fcntl.F_GET_SEALS)
    except OSError:
        raise Refused("not a memfd") from None
    if seals & SEALS != SEALS:
        raise Refused("not sealed")
    size = os.fstat(fd).st_size
    if size > MAX_BODY:
        raise Refused("too large")
    body = json.loads(os.pread(fd, size, 0))
    rec_b, sig, raw = body["record"].encode("utf-8"), bytes.fromhex(body["sig"]), body["procedure"].encode("utf-8")
    try:
        root_pub.verify(sig, rec_b, ec.ECDSA(hashes.SHA256()))
    except InvalidSignature:
        raise Refused("the record is not root's") from None
    rec = json.loads(rec_b)
    if rec.get("type") != "record":
        raise Refused(f"a signed {rec.get('type')!r}, not a record")
    if hashlib.sha256(raw).hexdigest() != rec.get("sha256"):
        raise Refused("the procedure is not the one root checked")
    if rec.get("target") != "virtual":
        raise Refused(f"target {rec.get('target')!r}: only the virtual desktop for now (stage 4a)")
    if not isinstance(rec.get("values"), dict) or not isinstance(rec.get("number"), int):
        raise Refused("record: number and values")
    return rec, raw


def run(rec: dict, raw: bytes, tell, display: str, work: Path) -> dict:
    """One run through the bench's runner in a window; `tell` gets every step and the end."""
    work.mkdir(parents=True, exist_ok=True, mode=0o700)
    (Path.home() / VIRTUAL_DIR).mkdir(parents=True, exist_ok=True, mode=0o700)
    import hashlib
    job = [{"proc_json": raw.decode("utf-8"), "sha256": hashlib.sha256(raw).hexdigest(), "params": rec["values"],
            "tag": "run", "locale": "it"}]
    (work / "job.json").write_text(json.dumps(job, ensure_ascii=False))
    progress = work / "progress.jsonl"
    progress.write_text("")
    env = {"PATH": "/usr/bin:/bin", "HOME": str(Path.home()), "LANG": "C.UTF-8",
           "N152_WINDOWED": display, "N152_PROGRESS": str(progress), "N152_SCRATCH": str(work / "bench")}
    p = subprocess.Popen(["/usr/bin/python3", "-I", "-B", str(HERE / "bench" / "lib_run.py"), "--scratch",
                          str(work / "bench"), "--job", str(work / "job.json")], env=env, stdout=subprocess.DEVNULL,
                         stderr=open(work / "lib_run.log", "wb"), close_fds=True)
    seen, end = 0, time.monotonic() + RUN_S
    while p.poll() is None and time.monotonic() < end:
        seen = _forward(progress, seen, rec["number"], tell)
        time.sleep(0.2)
    if p.poll() is None:
        p.kill()
        p.wait()
        out = {"state": "stopped", "why": f"longer than {RUN_S} s"}
    else:
        _forward(progress, seen, rec["number"], tell)
        out = _result(work)
        if out["state"] == "stopped" and "left no result" in out["why"]:
            out["why"] = _refused(work / "lib_run.log") or out["why"]       # C830: the bench's own reason
    tell({"number": rec["number"], **out})
    return out


def _forward(progress: Path, seen: int, number: int, tell) -> int:
    lines = progress.read_text(encoding="utf-8").splitlines()
    for line in lines[seen:]:
        try:
            tell({"number": number, **json.loads(line)})
        except ValueError:
            pass
    return len(lines)


def _refused(log: Path) -> str:
    """The bench's refusal, the last line naming one (its guard's words, e.g. «bench processes hold GPU devices»)."""
    try:
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    found = [ln.split("BenchRefused:", 1)[1].strip() for ln in lines if "BenchRefused:" in ln]
    return f"the bench refused: {found[-1]}"[:200] if found else ""


def _result(work: Path) -> dict:
    found = sorted((work / "bench").glob("run-*/lib/run.json"))
    if not found:
        return {"state": "stopped", "why": "the run left no result (the window closed?)"}
    r = json.loads(found[-1].read_text(encoding="utf-8"))
    if not r.get("ok"):
        return {"state": "stopped", "why": str(r.get("error") or "a step failed")[:200]}
    reads = [s["read"] for s in r.get("steps", []) if isinstance(s.get("read"), str)]
    return {"state": "done", **({"read": reads[-1][:200]} if reads else {})}


def serve(sock_path: Path = SOCK, display: str = "") -> None:
    from cryptography.hazmat.primitives import serialization
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.connect(str(sock_path))
    if peer_uid(s) != 0:
        s.close()
        raise Refused("the runner's socket is not root's")
    f = s.makefile("rb")
    hello = json.loads(f.readline())
    if hello.get("type") != "hello":
        raise Refused("no hello from root")
    root_pub = serialization.load_der_public_key(base64.b64decode(hello["pub"]))

    def tell(msg: dict) -> None:
        s.sendall(json.dumps(msg, ensure_ascii=False).encode() + b"\n")
    base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "aurora-desk" / "runs"
    while True:
        msg, anc, _flags, _ = s.recvmsg(16, socket.CMSG_SPACE(4))
        if not msg:
            return                                       # root closed: the unit starts again
        fds = [struct.unpack("i", d[:4])[0] for lvl, kind, d in anc if lvl == socket.SOL_SOCKET and kind == socket.SCM_RIGHTS]
        if msg != b"run\n" or len(fds) != 1:
            for fd in fds:
                os.close(fd)
            continue
        try:
            rec, raw = check(fds[0], root_pub)
        except (Refused, ValueError, KeyError, TypeError) as e:
            print(f"aurora-desk-runner: refused: {e}", file=sys.stderr)
            continue
        finally:
            os.close(fds[0])
        run(rec, raw, tell, display, Path(tempfile.mkdtemp(prefix=f"run-{rec['number']}-", dir=_mk(base))))


def _mk(p: Path) -> Path:
    p.mkdir(parents=True, exist_ok=True, mode=0o700)
    return p


def main() -> int:
    wd = os.environ.get("WAYLAND_DISPLAY", "")
    rt = os.environ.get("XDG_RUNTIME_DIR", "")
    if not wd or not rt.startswith("/run/user/"):
        print("aurora-desk-runner: needs the owner's Wayland session", file=sys.stderr)
        return 1
    display = wd if wd.startswith("/") else f"{rt}/{wd}"
    while True:
        try:
            serve(display=display)
        except (OSError, Refused) as e:
            print(f"aurora-desk-runner: {e}; again in 10 s", file=sys.stderr)
        time.sleep(10)


if __name__ == "__main__":
    sys.exit(main())
