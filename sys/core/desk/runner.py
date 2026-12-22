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

N157 4b part (a) (design draft 2 §1, §3, N3, N6, N7; PRED_N157_4Ba 13a51308): a record for the real desktop is
accepted only when every step's `do` is in DESKTOP_DO (refused before the launch, R1), before its expiry (30 s after
root signed it), and once (a register of the numbers run, kept on disk until they expire). The mode («real» for the
desktop) and root's sha256 reach lib_run as arguments taken from the signed record alone, never through job.json or
the environment (R1b). Beside the memfd root hands the read end of a pipe: the brake; it goes to lib_run (--brake-fd)
and the runner itself stops lib_run as soon as root closes its end.

N157 4b part (b) (PRED_N157_4Bb af9ac043): for a desktop record lib_run gets the desktop's addresses — this runner's
own display, session bus and runtime folder — under N157_REAL_WAYLAND / N157_REAL_BUS / N157_REAL_RUNTIME (lib_real
uses those names only, never what it inherits), plus the rendering knobs the runner has (RENDER; none on the owner's
session).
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
DESKTOP_DO = ("press", "press_each", "read", "wait")    # verifier.DESKTOP_DO: on the real desktop only these
TARGETS = ("virtual", "desktop")
RENDER = ("LIBGL_ALWAYS_SOFTWARE", "__EGL_VENDOR_LIBRARY_FILENAMES", "__GLX_VENDOR_LIBRARY_NAME", "GBM_BACKEND",
          "GBM_ALWAYS_SOFTWARE", "QT_QUICK_BACKEND", "GSK_RENDERER", "CUDA_VISIBLE_DEVICES")   # lib_real.RENDER


class Refused(ValueError):
    """A delivery this runner does not run."""


def peer_uid(conn: socket.socket) -> int:
    creds = conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
    return struct.unpack("3i", creds)[1]


class Register:
    """The numbers this runner ran, until their record expires (after that the expiry refuses them anyway); on disk,
    so a runner restarted within the expiry does not run one twice."""

    def __init__(self, path: Path | None = None, clock=time.time):
        self.path, self.clock, self.seen = path, clock, {}
        try:
            if path is not None and path.is_file() and not path.is_symlink():
                self.seen = {int(k): float(v) for k, v in json.loads(path.read_text(encoding="utf-8")).items()}
        except (OSError, ValueError, AttributeError, TypeError):
            self.seen = {}

    def __contains__(self, number: int) -> bool:
        return number in self.seen

    def add(self, number: int, expires: float) -> None:
        now = self.clock()
        self.seen = {n: e for n, e in self.seen.items() if e >= now}
        self.seen[number] = expires
        if self.path is not None:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({str(n): e for n, e in self.seen.items()}))
            os.replace(tmp, self.path)


def _sealed(fd: int) -> dict:
    """The JSON body of a sealed memfd root handed over (write, grow, shrink and seals forbidden), or Refused."""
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
    return json.loads(os.pread(fd, size, 0))


def check(fd: int, root_pub, clock=time.time, register: Register | None = None) -> tuple[dict, bytes]:
    """The record and the procedure's bytes of one delivery, or Refused."""
    import hashlib
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    body = _sealed(fd)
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
    if rec.get("target") not in TARGETS:
        raise Refused(f"target {str(rec.get('target'))[:20]!r}: unknown")
    if not isinstance(rec.get("values"), dict) or not isinstance(rec.get("number"), int):
        raise Refused("record: number and values")
    exp = rec.get("expires")
    if not isinstance(exp, (int, float)) or isinstance(exp, bool) or clock() > exp:
        raise Refused("the record expired (or has no expiry)")
    if register is not None and rec["number"] in register:
        raise Refused(f"run {rec['number']} already")
    if rec["target"] == "desktop":
        steps = json.loads(raw).get("steps", [])
        bad = sorted({str(s.get("do")) if isinstance(s, dict) else "?" for s in steps} - set(DESKTOP_DO))
        if bad or not steps:
            raise Refused(f"on the real desktop not: {', '.join(bad) or 'no steps'} (only {', '.join(DESKTOP_DO)})")
    if register is not None:
        register.add(rec["number"], float(exp))
    return rec, raw


def lib_argv(rec: dict, work: Path, brake_fd: int) -> list[str]:
    """lib_run's command: the mode and root's sha256 from the signed record only (R1b, N6)."""
    return ["/usr/bin/python3", "-I", "-B", str(HERE / "bench" / "lib_run.py"), "--scratch", str(work / "bench"),
            "--job", str(work / "job.json"), "--mode", "real" if rec["target"] == "desktop" else "virtual",
            "--sha256", str(rec["sha256"]), "--brake-fd", str(brake_fd), "--expires", str(float(rec["expires"]))]


def real_session(display: str, environ=None) -> dict:
    """The desktop a real-mode run acts on: this runner's own session (its display, bus and runtime folder), plus the
    rendering knobs it has (none on the owner's session; software GL on the virtual desktop's bench)."""
    environ = os.environ if environ is None else environ
    out = {"N157_REAL_WAYLAND": display, "N157_REAL_BUS": environ.get("DBUS_SESSION_BUS_ADDRESS", ""),
           "N157_REAL_RUNTIME": environ.get("XDG_RUNTIME_DIR", "")}
    out.update({k: environ[k] for k in RENDER if k in environ})
    return out


def brake_armed(fd: int) -> bool:
    """lib_mode.brake_armed (the same read): True = root closed its end, STOP."""
    import errno
    try:
        os.set_blocking(fd, False)
        os.read(fd, 1)
    except BlockingIOError:
        return False
    except OSError as e:
        return e.errno != errno.EAGAIN
    return True


def run(rec: dict, raw: bytes, tell, display: str, work: Path, brake_fd: int = -1) -> dict:
    """One run through the bench's runner in a window; `tell` gets every step and the end."""
    work.mkdir(parents=True, exist_ok=True, mode=0o700)
    (Path.home() / VIRTUAL_DIR).mkdir(parents=True, exist_ok=True, mode=0o700)
    # the bytes' sha256 was checked against the record (check); root's goes to lib_run by argument (N6)
    job = [{"proc_json": raw.decode("utf-8"), "params": rec["values"], "tag": "run", "locale": "it"}]
    (work / "job.json").write_text(json.dumps(job, ensure_ascii=False))
    progress = work / "progress.jsonl"
    progress.write_text("")
    env = {"PATH": "/usr/bin:/bin", "HOME": str(Path.home()), "LANG": "C.UTF-8",
           "N152_WINDOWED": display, "N152_PROGRESS": str(progress), "N152_SCRATCH": str(work / "bench")}
    if rec["target"] == "desktop":                       # N157 4b (b): lib_real's desktop, by these names only
        env.update(real_session(display))
    p = subprocess.Popen(lib_argv(rec, work, brake_fd), env=env, stdout=subprocess.DEVNULL,
                         stderr=open(work / "lib_run.log", "wb"), close_fds=True,
                         pass_fds=(brake_fd,) if brake_fd >= 0 else ())
    seen, end, braked = 0, time.monotonic() + RUN_S, False
    while p.poll() is None and time.monotonic() < end:
        seen = _forward(progress, seen, rec["number"], tell)
        if brake_fd >= 0 and brake_armed(brake_fd):      # root closed its end: the brake, or root gone
            braked = True
            break
        time.sleep(0.2)
    if p.poll() is None:
        p.kill()
        p.wait()
        out = {"state": "stopped", "why": "the brake" if braked else f"longer than {RUN_S} s"}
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


# ---- N178 step 5: a plan session (design v2 F1, F2, F4, F10) ---------------------------------------------------------
PLAN_TYPES = ("plan_open", "plan_record")
PLAN_RUN_S = 120
PLAN_TARGETS = ("virtual", "desktop")                   # verifier_plan's own list (root signs only those)
SESSION_S = 600                                        # a plan session, all its plans included


def machine_id() -> str:
    """desk/verifier_plan._machine_id: this computer as root names it in plan_open and plan_record."""
    import hashlib
    try:
        return hashlib.sha256(Path("/etc/machine-id").read_bytes().strip()).hexdigest()[:16]
    except OSError:
        return "unknown"


def check_signed(fd: int, root_pub, kind: str, clock=time.time) -> dict:
    """A plan_open or plan_record from root: sealed, root's signature, its type, not expired, for this user and PC."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    body = _sealed(fd)
    rec_b, sig = body["record"].encode("utf-8"), bytes.fromhex(body["sig"])
    try:
        root_pub.verify(sig, rec_b, ec.ECDSA(hashes.SHA256()))
    except InvalidSignature:
        raise Refused("not root's") from None
    rec = json.loads(rec_b)
    if kind not in PLAN_TYPES or rec.get("type") != kind:
        raise Refused(f"a signed {rec.get('type')!r}, not a {kind}")
    exp = rec.get("expires")
    if not isinstance(exp, (int, float)) or isinstance(exp, bool) or clock() > exp:
        raise Refused("expired (or no expiry)")
    if rec.get("owner_uid") != os.getuid() or rec.get("pc") != machine_id() or rec.get("target") not in PLAN_TARGETS:
        raise Refused("not for this user, this computer or a known desktop")
    return rec


def plan_ok(rec: dict, session: dict) -> None:
    """The plan_record is for the table this session read and sent: app, process, and the table's own digest."""
    sys.path.insert(0, str(HERE.parent))
    from desk import element_table
    if rec.get("pointer", False) is not session.get("pointer", False):   # review 18 Dec #6
        raise Refused("the plan's mouse is not the session's")
    if rec.get("target") != session.get("target", "virtual"):
        raise Refused("the plan's desktop is not the session's")
    t = session.get("table")
    if t is None:
        raise Refused("no table read in this session")
    if rec.get("app") != {"exe": session["exe"], "pid": t["pid"]}:
        raise Refused("another app or process")
    table = element_table.build(Path(session["exe"]).name, t["pid"], tuple(t["frame"]), t["raw"])
    if rec.get("table_sha256") != element_table.digest(session["exe"], t["pid"], table):
        raise Refused("not the table this session read")
    if not isinstance(rec.get("lines"), list) or not isinstance(rec.get("run_s"), (int, float)) \
            or rec["run_s"] > PLAN_RUN_S:
        raise Refused("record: lines and run_s")


def plan_session(rec: dict, conn: socket.socket, root_pub, tell, display: str, work: Path, brake_fd: int,
                 register: Register) -> dict:
    """One session: lib_plan on the virtual desktop reads the app; each table goes to root, each plan_record comes
    back on this connection and is checked here against the LATEST table, then lib_plan runs it; plans in a row (owner,
    18 Dec) up to lib_plan's MAX_PLANS, the first doubt ends the session; the brake stops it at any time."""
    import select
    n, exe = rec["session"], rec["exe"]
    work.mkdir(parents=True, exist_ok=True, mode=0o700)
    env = {"PATH": "/usr/bin:/bin", "HOME": str(Path.home()), "LANG": "C.UTF-8", "N152_WINDOWED": display,
           "N152_SCRATCH": str(work / "bench")}
    real = rec["target"] == "desktop"
    if real:                                             # the owner's own session, by lib_real's names only
        env.update(real_session(display))
    open_s = min(float(rec.get("open_s", 180)), 180.0)
    p = subprocess.Popen(["/usr/bin/python3", "-I", "-B", str(HERE / "bench" / "lib_plan.py"), "--scratch",
                          str(work / "bench"), "--work", str(work), "--exe", exe, "--open-s", str(open_s),
                          "--target", rec["target"], *(["--pointer"] if rec.get("pointer") is True else []),
                          *(["--brake-fd", str(brake_fd)] if real and brake_fd >= 0 else [])],
                         env=env, stdout=subprocess.DEVNULL, stderr=open(work / "lib_plan.log", "wb"), close_fds=True,
                         pass_fds=(brake_fd,) if real and brake_fd >= 0 else ())
    session, k, seen, why = {"exe": exe, "pointer": rec.get("pointer") is True, "target": rec["target"]}, 0, 0, None
    end = time.monotonic() + SESSION_S
    while p.poll() is None and time.monotonic() < end:
        if brake_fd >= 0 and brake_armed(brake_fd):
            why = "the brake"
            break
        rf = work / f"result-{k}.json"
        if (work / f"plan-{k}.json").exists() and rf.exists():     # plan k ran: its result, then the next table
            try:
                res = json.loads(rf.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                res = None
            if res is not None:
                tell({"number": n, "plan": {"index": k, **{x: str(res.get(x) or "")[:200] for x in ("state", "why")},
                                            "read": "; ".join(map(str, res.get("said") or []))[:200]}})
                session.pop("table", None)
                k += 1
        tf = work / f"table-{k}.json"
        if "table" not in session and tf.exists():
            try:                                             # lib_plan writes it whole (tmp + rename); a bad one
                t = json.loads(tf.read_text(encoding="utf-8"))   # is read again on the next turn
                session["table"] = {x: t[x] for x in ("pid", "frame", "raw")}
            except (OSError, ValueError, KeyError, TypeError):
                continue
            tell({"number": n, "table": dict(session["table"])})
        if (work / "progress.jsonl").exists():
            seen = _forward(work / "progress.jsonl", seen, n, tell)
        r, _, _ = select.select([conn], [], [], 0.2)
        if not r:
            continue
        msg, anc, _f, _ = conn.recvmsg(16, socket.CMSG_SPACE(8))
        fds = [fd for lvl, kind, d in anc if lvl == socket.SOL_SOCKET and kind == socket.SCM_RIGHTS
               for fd in struct.unpack(f"{len(d) // 4}i", d[:len(d) - len(d) % 4])]
        try:
            if not msg:
                why = "root closed"
                break
            if msg != b"planrun\n" or len(fds) != 1 or (work / f"plan-{k}.json").exists():
                continue                                     # one plan per table; nothing else while it is open
            try:
                pr = check_signed(fds[0], root_pub, "plan_record")
                plan_ok(pr, session)                         # against the table of THIS step (k)
                if pr["number"] in register:
                    raise Refused(f"plan {pr['number']} already")
                register.add(pr["number"], float(pr["expires"]))
            except (Refused, ValueError, KeyError, TypeError) as e:
                why = f"the runner refused the plan: {e}"[:200]
                break
            tmp = work / "plan.tmp"
            tmp.write_text(json.dumps({"lines": pr["lines"], "run_s": pr["run_s"]}, ensure_ascii=False))
            os.replace(tmp, work / f"plan-{k}.json")
        finally:
            for fd in fds:
                os.close(fd)
    if p.poll() is None:
        p.kill()
        p.wait()
        out = {"state": "stopped", "why": why or "longer than the session's limit"}
    else:
        rf = work / f"result-{k}.json"
        if (work / f"plan-{k}.json").exists() and rf.exists():   # the last plan's result, if not told yet
            try:
                res = json.loads(rf.read_text(encoding="utf-8"))
                tell({"number": n, "plan": {"index": k, **{x: str(res.get(x) or "")[:200] for x in ("state", "why")},
                                            "read": "; ".join(map(str, res.get("said") or []))[:200]}})
            except (OSError, ValueError):
                pass
        try:
            fin = json.loads((work / "end.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            fin = {"state": "stopped", "why": "the session left no result"}
        out = {"state": "done" if fin.get("state") == "done" else "stopped", "why": str(fin.get("why") or "")[:200]}
        out = {x: v for x, v in out.items() if v}
    tell({"number": n, **out})
    return out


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
    register = Register(_mk(base) / "executed.json")
    while True:
        msg, anc, _flags, _ = s.recvmsg(16, socket.CMSG_SPACE(8))
        if not msg:
            return                                       # root closed: the unit starts again
        fds = [fd for lvl, kind, d in anc if lvl == socket.SOL_SOCKET and kind == socket.SCM_RIGHTS
               for fd in struct.unpack(f"{len(d) // 4}i", d[:len(d) - len(d) % 4])]
        if msg == b"plan\n" and len(fds) == 2:            # N178 step 5: a plan session (memfd, brake's read end)
            try:
                rec = check_signed(fds[0], root_pub, "plan_open")
            except (Refused, ValueError, KeyError, TypeError) as e:
                print(f"aurora-desk-runner: plan refused: {e}", file=sys.stderr)
                rec = None
                if (n := _number_of(fds[0], "session")) is not None:   # root's busy closes (its own session only)
                    tell({"number": n, "state": "stopped", "why": f"the runner refused: {e}"[:200]})
            finally:
                os.close(fds[0])
            try:
                if rec is not None:
                    plan_session(rec, s, root_pub, tell, display,
                                 Path(tempfile.mkdtemp(prefix=f"plan-{rec['session']}-", dir=_mk(base))), fds[1], register)
            finally:
                os.close(fds[1])
            continue
        if msg != b"run\n" or len(fds) != 2:            # the memfd and the brake's read end
            for fd in fds:
                os.close(fd)
            continue
        try:
            rec, raw = check(fds[0], root_pub, register=register)
        except (Refused, ValueError, KeyError, TypeError) as e:
            print(f"aurora-desk-runner: refused: {e}", file=sys.stderr)
            os.close(fds[1])
            if (n := _number_of(fds[0])) is not None:     # root's busy closes (only a number root handed over counts)
                tell({"number": n, "state": "stopped", "why": f"the runner refused: {e}"[:200]})
            continue
        finally:
            os.close(fds[0])
        try:
            run(rec, raw, tell, display, Path(tempfile.mkdtemp(prefix=f"run-{rec['number']}-", dir=_mk(base))), fds[1])
        finally:
            os.close(fds[1])


def _number_of(fd: int, key: str = "number") -> int | None:
    try:
        n = json.loads(json.loads(os.pread(fd, MAX_BODY, 0))["record"])[key]
        return n if isinstance(n, int) and not isinstance(n, bool) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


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
