# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 (PRED_N157_TRUST 24b74cba): root approves a draft for the person who taught it and keeps the owner's trust list —
asked from Aurora Desktop's window through pkexec (the system's authentication popup: owner, 2 Dec, «vorrei evitare il
terminale»).

The two libraries (owner, 2 Dec: «le generali le approviamo noi 2, così chi scarica Aurora ha un pacchetto azioni per
ogni installazione … nelle personali ci finiscono in bozze o approvate quelle che ogni utente insegna ad Aurora»):
the general one comes with the code, prepared and signed by its maintainers — a click never touches it; the personal
one is each person's: drafts in their own folder, approved ones in a folder of root's for them.

approve <os>/<program>/<name> [--replace]
    the draft read from the person's own library (the user pkexec or sudo names; three slugs, no link followed),
    checked as a personal procedure (id per:), and copied as it is into /var/lib/aurora-desk-public/users/<uid>/
    (root's alone, readable): from there the verifier runs it for that person, and nobody but root can change it.
    One approved already is replaced only with --replace.
trust <id> --per-day N  /  untrust <id>
    the owner's trust list as the verifier reads it since stage 1 ({"entries": [{id, sha256, per_day, limits}],
    "signature"}), the sha256 of the very bytes root holds (gen: root's copy of the general library; per: the
    person's approved folder); a copy without the signature for the window to read.
rearm  (N157 4b, N2)
    lifts the brake's latch (/var/lib/aurora-desk/brake.json): only here, from the window with the password — never
    from a socket; the verifier reads the latch from disk at every request, so no restart.
target desktop on|off  (N157 4b §2)
    the machine's ceiling in verifier.json («targets»; the virtual desktop is always in it).
approve, trust, untrust and target restart the verifier (the latch stays: it is on disk). For now the person must be
this installation's owner; N177 brings each user's own.
"""
from __future__ import annotations

import hashlib
import json
import os
import pwd
import re
import subprocess
import sys
from pathlib import Path

SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
OSES = ("linux", "windows", "macos")
DRAFTS = Path(".local/state/aurora-desk/library/bozze")     # under the person's home (desk/app/store.py)
LIBRARY = Path("sys/core/desk/library")
ETC = Path("/etc/aurora/desk")
PUBLIC = Path("/var/lib/aurora-desk-public")                 # written by root alone, readable by all
STATE = Path("/var/lib/aurora-desk")                         # the verifier's own (counts.json, brake.json, busy.json)
MAX_DRAFT = 256 * 1024
PER_DAY_MAX = 50
ID = re.compile(r"(gen|per):([a-z0-9][a-z0-9-]*)/([a-z0-9][a-z0-9-]*)/([a-z0-9][a-z0-9-]*)")


class Refused(ValueError):
    """Said to the owner, nothing changed."""


def person() -> pwd.struct_passwd:
    """The user who asked: pkexec's PKEXEC_UID, else sudo's SUDO_USER; never root itself."""
    uid = os.environ.get("PKEXEC_UID")
    if uid and uid.isdigit():
        p = pwd.getpwuid(int(uid))
    elif os.environ.get("SUDO_USER"):
        p = pwd.getpwnam(os.environ["SUDO_USER"])
    else:
        raise Refused("from Aurora Desktop (or sudo): the person who asks must be known")
    if p.pw_uid == 0:
        raise Refused("not for root's own account")
    return p


def parts_of(rel: str) -> tuple[str, str, str]:
    bits = rel.split("/")
    if len(bits) != 3 or bits[0] not in OSES or not all(SLUG.fullmatch(b) for b in bits):
        raise Refused(f"not a draft's name: {rel[:80]!r} (os/program/name, letters, digits and -)")
    return bits[0], bits[1], bits[2]


def read_nofollow(base: Path, parts: list[str], limit: int = MAX_DRAFT) -> bytes:
    """A file under `base`, every component opened without following a link (the person's home is theirs to change)."""
    fd = os.open(str(base), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for p in parts[:-1]:
            nfd = os.open(p, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = nfd
        f = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd)
        try:
            data = os.read(f, limit + 1)
        finally:
            os.close(f)
    except OSError as e:
        raise Refused(f"the draft does not read ({e.strerror}): no link is followed") from None
    finally:
        os.close(fd)
    if len(data) > limit:
        raise Refused("the draft is too large")
    return data


def as_personal(raw: bytes, os_: str, program: str, name: str, check_dir: Path) -> bytes:
    """The draft as it is (id per:), checked by library_check in a folder of root's own; its bytes kept."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from desk import library_check
    try:
        d = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise Refused("the draft is not JSON") from None
    if not isinstance(d, dict) or d.get("id") != f"per:{os_}/{program}/{name}":
        raise Refused("the draft's id is not its folder's")
    probe = check_dir / os_ / program / f"{name}.json"
    probe.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    probe.write_bytes(raw)
    errs = library_check.check(probe, check_dir, ns="per", data=raw)
    if errs:
        raise Refused("not a valid procedure: " + "; ".join(errs[:4]))
    return raw


def personal_dir(uid: int, public: Path = PUBLIC) -> Path:
    return public / "users" / str(uid)


def _dirs(top: Path, rel: list[str]) -> None:
    """Folders made under `top`, none of them a link, root's and 0755."""
    cur = top
    for p in rel:
        cur = cur / p
        if cur.is_symlink():
            raise Refused(f"{cur} is a link: refused")
        if not cur.exists():
            os.mkdir(cur, 0o755)
            os.chmod(cur, 0o755)                        # whatever the umask: readable, written by root alone
        elif not cur.is_dir():
            raise Refused(f"{cur} is not a folder")


def approve(write, rel: str, replace: bool, home: Path, uid: int, check_dir: Path, public: Path = PUBLIC) -> dict:
    os_, program, name = parts_of(rel)
    raw = read_nofollow(home, [*DRAFTS.parts, os_, program, f"{name}.json"])
    out = as_personal(raw, os_, program, name, check_dir)
    target = personal_dir(uid, public) / os_ / program / f"{name}.json"
    exists = target.exists()
    if exists and not replace:
        raise Refused(f"per:{os_}/{program}/{name} is approved already: «sostituisci» to replace it")
    if not public.is_dir():
        public.mkdir(mode=0o755)
    _dirs(public, ["users", str(uid), os_, program])
    write(target, out, 0o644, (0, 0))
    return {"id": f"per:{os_}/{program}/{name}", "replaced": exists, "sha256": hashlib.sha256(out).hexdigest()}


def _entries(etc: Path, public_hex: str, verify) -> list:
    f = etc / "trust.json"
    if not f.is_file():
        return []
    t = json.loads(f.read_text(encoding="utf-8"))
    body = json.dumps(t.get("entries", []), sort_keys=True, separators=(",", ":")).encode()
    if not verify(body, t.get("signature", ""), public_hex):
        return []                                       # a list that does not hold its signature: started again
    return [e for e in t.get("entries", []) if isinstance(e, dict) and e.get("id")]


def trust(write, lib: Path, proc_id: str, per_day: int | None, ethics, key, etc: Path = ETC,
          public: Path = PUBLIC, uid: int | None = None) -> list:
    """per_day None: untrust. Returns the list as it is now (ids and caps)."""
    m = ID.fullmatch(proc_id or "")
    if not m:
        raise Refused("not a procedure's id (gen: or per:os/program/name)")
    public_hex, problem = ethics.owner_public_key()
    if not public_hex:
        raise Refused(problem or "no owner's key")
    entries = [e for e in _entries(etc, public_hex, ethics._verify) if e["id"] != proc_id]
    if per_day is not None:
        if not 1 <= per_day <= PER_DAY_MAX:
            raise Refused(f"per day: from 1 to {PER_DAY_MAX}")
        top = lib / LIBRARY if m.group(1) == "gen" else personal_dir(uid if uid is not None else -1, public)
        f = top / m.group(2) / m.group(3) / f"{m.group(4)}.json"
        if not f.is_file() or f.is_symlink():
            raise Refused(f"{proc_id} is not among the approved ones (approve it first)")
        entries.append({"id": proc_id, "sha256": hashlib.sha256(f.read_bytes()).hexdigest(), "per_day": per_day,
                        "limits": {}})
    entries.sort(key=lambda e: e["id"])
    body = json.dumps(entries, sort_keys=True, separators=(",", ":")).encode()
    write(etc / "trust.json", (json.dumps({"entries": entries, "signature": key.sign(body).hex()}, indent=1)
                               + "\n").encode(), 0o600, (0, 0))
    if not public.is_dir():
        public.mkdir(mode=0o755)
    shown = [{"id": e["id"], "per_day": e["per_day"]} for e in entries]
    write(public / "trust.json", (json.dumps({"entries": shown}, indent=1) + "\n").encode(), 0o644, (0, 0))
    return shown


def rearm(write, state: Path = STATE) -> bool:
    """N2: the latch lifted on disk; False when there was none (nothing to lift)."""
    f = state / "brake.json"
    if not state.is_dir() or state.is_symlink() or not (f.is_file() or f.is_symlink()):
        return False
    import time
    write(f, json.dumps({"latched": False, "since": round(time.time(), 3), "source": "rearm"}).encode(), 0o600, (0, 0))
    return True


def target(write, which: str, on: bool, etc: Path = ETC) -> list:
    """§2: the ceiling in verifier.json; «virtual» always in it. Returns the targets now."""
    if which != "desktop":
        raise Refused("target: only «desktop» is turned on or off (the virtual desktop is always on)")
    f = etc / "verifier.json"
    if not f.is_file() or f.is_symlink():
        raise Refused("first `sudo aurora-root desk pair`")
    conf = json.loads(f.read_text(encoding="utf-8"))
    conf["targets"] = ["desktop", "virtual"] if on else ["virtual"]
    write(f, (json.dumps(conf, indent=1) + "\n").encode(), 0o600, (0, 0))
    return conf["targets"]


BROWSERS = ("chrome", "chromium", "firefox", "brave", "opera", "vivaldi", "edge", "epiphany", "falkon", "konqueror")


def apps(write, action: str, exe: str = "", etc: Path = ETC) -> list:
    """N178 (18 Dec): the programs Aurora may read and act on with free plans (verifier.json «plan_apps»; none unless
    root lists them). An entry is what /proc/PID/exe reads: a real path, a root-owned regular file nobody else may
    write. Browsers stay out until the per-user ticks (N187). Returns the list now."""
    import os
    import stat as st
    f = etc / "verifier.json"
    if not f.is_file() or f.is_symlink():
        raise Refused("first `sudo aurora-root desk pair`")
    conf = json.loads(f.read_text(encoding="utf-8"))
    now = [str(a) for a in conf.get("plan_apps", [])]
    if action == "list":
        return now
    if not exe.startswith("/") or os.path.realpath(exe) != exe:
        raise Refused(f"{exe!r}: the program's real absolute path (as /proc/PID/exe reads it)")
    if action == "add":
        info = os.stat(exe)
        if not st.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022 or not info.st_mode & 0o111:
            raise Refused(f"{exe}: a root-owned program nobody else may change")
        if any(b in Path(exe).name.lower() for b in BROWSERS):
            raise Refused("browsers are not in this version (N187: each user's ticks)")
        now = sorted(set(now) | {exe})
    elif action == "remove":
        now = [a for a in now if a != exe]
    else:
        raise Refused("apps: list | add PATH | remove PATH")
    conf["plan_apps"] = now
    write(f, (json.dumps(conf, indent=1) + "\n").encode(), 0o600, (0, 0))
    return now


def main(args: list[str], write, repo: Path, lib: Path, run=subprocess.run) -> int:
    sys.path.insert(0, str(lib / "sys" / "core" / "script"))
    sys.path.insert(0, str(lib / "sys" / "core"))
    from aurora import sys_ethics
    import sys_ethics_sign as S
    import tempfile
    try:
        p = person()
        if p.pw_uid != repo.stat().st_uid:
            raise Refused("for now only this installation's owner (N177 will bring each user's own)")
        if args[:1] == ["approve"] and len(args) in (2, 3) and args[2:] in ([], ["--replace"]):
            with tempfile.TemporaryDirectory(prefix="aurora-desk-approve-") as d:
                out = approve(write, args[1], args[2:] == ["--replace"], Path(p.pw_dir), p.pw_uid, Path(d))
            print(f"  ✅ approvata per te: {out['id']}{' (sostituita)' if out['replaced'] else ''}")
        elif args[:1] == ["trust"] and len(args) == 4 and args[2] == "--per-day" and args[3].isdigit():
            trust(write, lib, args[1], int(args[3]), sys_ethics, S.load_private(sys_ethics.PRIVATE_KEY), uid=p.pw_uid)
            print(f"  ⭐ fidata: {args[1]}, al massimo {int(args[3])} volte al giorno senza chiedere al telefono")
        elif args == ["rearm"]:
            print("  🟢 freno riarmato: Aurora può di nuovo chiedere di agire" if rearm(write)
                  else "  il freno non era tirato: niente da riarmare")
            return 0
        elif args[:2] == ["target", "desktop"] and len(args) == 3 and args[2] in ("on", "off"):
            now = target(write, "desktop", args[2] == "on")
            print(f"  bersagli permessi su questo computer: {', '.join(now)}"
                  + (" (sul desktop vero sempre col telefono, il freno vivo)" if "desktop" in now else ""))
        elif args[:1] == ["apps"] and (args[1:] == ["list"] or (len(args) == 3 and args[1] in ("add", "remove"))):
            now = apps(write, args[1], args[2] if len(args) == 3 else "")
            print("  programmi su cui Aurora può fare piani: " + (", ".join(now) or "nessuno"))
            if args[1] == "list":
                return 0
        elif args[:1] == ["untrust"] and len(args) == 2:
            trust(write, lib, args[1], None, sys_ethics, S.load_private(sys_ethics.PRIVATE_KEY), uid=p.pw_uid)
            print(f"  ✖ non più fidata: {args[1]} (chiede di nuovo al telefono)")
        else:
            raise Refused("desk: approve OS/PROGRAM/NAME [--replace] | trust ID --per-day N | untrust ID | rearm | "
                          "target desktop on|off | apps list|add PATH|remove PATH")
    except Refused as e:
        print(f"desk: {e}", file=sys.stderr)
        return 1
    run(["/usr/bin/systemctl", "try-restart", "aurora-desk-verifier.service"], check=False)
    return 0
