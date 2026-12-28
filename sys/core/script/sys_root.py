#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""aurora-root: the one way root acts for Aurora, and it trusts only the code the owner signed (owner, 9 Nov: «chiudere
il problema di root… la semplicità deve restare»).

Aurora's folder is writable by her services' account (she applies the changes the owner approves), so root never runs
it as it is: this launcher runs with the system's Python (-I, never the .venv) from root's own copy of the code,
/usr/local/lib/aurora, reads every file of the code base once, compares it with the owner's signature (Ed25519, the
key in /etc/aurora) and works only on those very bytes: an installer is run from a copy in root's own temporary
folder, the root copy is written from what was signed. What changed since the last signature is listed and the owner
answers «s» to sign it: one command, one question.

    sudo aurora-root                    what is signed, what changed, the root copy
    sudo aurora-root sign               sign what changed (the list first), then root's copy follows
    sudo aurora-root install systemd    the units, polkit, Aurora's sealed key (also: nft, avscan, tunnel [status|remove], evidentia [--nas smb://…] [--sources DIR|-], slicer [--version X])
    sudo aurora-root exempt | private-cloud | verify-key | keygen [--rotate]
    sudo aurora-root restore --plan latest | --apply latest [--parts config]   a backup back (C538)
    sudo aurora-root account [--dry-run]  the services on their own account (C556: never sudo .venv/bin/python)
    sudo aurora-root nvidia toolkit|driver|llama …   the GPU's steps, from root's signed copy (C556)
    sudo aurora-root desk pair [--allow DIR]   the desktop verifier's key, its public half to pair the phone (N157)
    sudo aurora-root app build [--to DIR | --dist]   the phone app, from root's signed copy, as the owner (C822)
    aurora-root verify                  no sudo: 0 when every file is as signed (the owner's scripts ask it first)
    first time, from Aurora's folder:   sudo /usr/bin/python3 -I sys/core/script/sys_root.py setup

Restarting Aurora from the WebUI is not root's: polkit lets the services' account do it (50-aurora.rules), unchanged.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

LIB = Path("/usr/local/lib/aurora")
CONF = Path("/etc/aurora/root.conf")
SHIM = Path("/usr/local/sbin/aurora-root")
HERE = Path(__file__).resolve()
STEPS = {k: f"sys/deploy/{v}" for k, v in (("systemd",) * 2, ("nft",) * 2, ("tunnel", "cloudflared"), ("avscan",) * 2)}
# what root keeps of the code: the package and the scripts root runs (its units', this launcher's own)
LIB_SCRIPTS = ("sys_nas_mount.py", "sys_backup_retime.py", "sys_cert_perms.py", "sys_ethics_sign.py", "sys_root.py",
               "sys_root_sync.py", "sys_key_seal.py", "sys_restore.py", "sys_env_sync.py",
               "sys_service_account.py", "sys_nvidia.sh",      # C556: the account's and the GPU's cards, as signed
               "shadow_seed.py",       # C738: what the owner's own account runs, never the repo's writable copy
               "sys_root_desk.py", "sys_root_desk_units.py",   # N152: install/uninstall desk, its units (C738)
               "sys_root_desk_trust.py",   # N157: approve a draft, the trust list (from Aurora Desktop, pkexec)
               "sys_root_evidentia.py", "sys_root_evidentia_nas.py",   # Evidentia as an add-on: its service runs from root's copy (27 Nov)
               "sys_root_slicer.py", "sys_root_export.py")   # N180 C; C1116: the 3D printing slicer system-wide (the add-ons: ADDONS)
ADDONS = {"evidentia": "sys_root_evidentia", "slicer": "sys_root_slicer"}   # install/uninstall <name>: main(action, …)
SHIM_TEXT = f'#!/bin/sh\n# aurora-root (sys/core/script/sys_root.py): root\'s copy, the system\'s Python\nexec /usr/bin/python3 -I {LIB}/sys/core/script/sys_root.py "$@"\n'


def die(msg: str) -> None:
    print(f"✗ {msg}", file=sys.stderr)
    raise SystemExit(1)


def _root_owned(p: Path) -> bool:
    st = os.lstat(p)
    return st.st_uid == 0 and not st.st_mode & 0o022 and not os.path.islink(p)


def repo() -> Path:
    """Aurora's folder: written down by root at setup when run from root's copy; this file's own at setup."""
    if HERE.is_relative_to(LIB):
        for q in (CONF.parent, CONF):
            if not q.exists() or not _root_owned(q):
                die(f"{q} missing or not root's: run the setup again from Aurora's folder")
        return Path(CONF.read_text(encoding="utf-8").strip())
    return HERE.parents[3]


REPO = repo()
if __name__ == "__main__" and not HERE.is_relative_to(LIB):
    # C592 (audit F2): the one-time setup runs from Aurora's folder, whose __pycache__ the services' account writes —
    # Python would run a compiled file planted there instead of the source the owner signs. Compiled files are looked
    # for only under a folder of root's (nobody else writes /usr/local/lib), and none is written.
    sys.dont_write_bytecode = True
    sys.pycache_prefix = f"{LIB}.pycache"
# C805 (audit 1 Dec): the refusal before any import of Aurora's package — run by root from the writable tree, the
# import itself already ran code the services' account can write (the refusal in main() came after it)
if __name__ == "__main__" and SHIM.exists() and not HERE.is_relative_to(LIB) and os.geteuid() == 0:
    die("usa: sudo aurora-root … — questa copia sta nella cartella che i servizi possono scrivere")
os.environ["INSTALL_ROOT"] = str(REPO)                 # sys_config: the installation's data, never its code
os.environ.setdefault("AURORA_ENV_FILE", str(REPO / ".env"))
os.environ["AURORA_ROOT_LAUNCHER"] = "1"              # sys_ethics_sign: called from here, not run by hand
sys.path.insert(0, str(HERE.parents[1]))               # the package beside this script: root's copy (or the setup's)
sys.path.insert(0, str(HERE.parent))

from aurora import sys_ethics, sys_unit_check as U, sys_venv_modes  # noqa: E402


# ---- the code base, read once ----------------------------------------------------------------------------------
def _read(path: Path) -> bytes:
    """C1112: through no link at any step, a regular file not root's (a swapped folder leaked a root file to LIB)."""
    try:
        d = _dirfd(path.parent)
    except OSError as e:                                 # a missing folder is said as before, a link is refused
        raise e if isinstance(e, FileNotFoundError) else SystemExit(f"✗ {path.parent}: {e.strerror}: refused")
    try:
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=d)
    finally:
        os.close(d)
    with os.fdopen(fd, "rb") as h:
        st = os.fstat(h.fileno())
        if not stat.S_ISREG(st.st_mode) or (st.st_uid == 0 and os.geteuid() == 0 and path.is_relative_to(REPO)):
            die(f"{path}: not a regular file, or root's inside Aurora's folder: refused")
        return h.read()


def snapshot(files: list[str] | None = None) -> dict[str, bytes]:
    """Every file the owner signs, its bytes read once: what root signs, checks and runs is this, nothing read later.
    `files`: the list as the code just signed makes it (C580), instead of root's copy's."""
    out, links = {}, []
    for rel in (sys_ethics.code_files(REPO) if files is None else files):
        p = REPO / rel
        if p.is_symlink() or any((REPO / q).is_symlink() for q in Path(rel).parents if str(q) != "."):
            links.append(rel)
            continue
        out[rel] = _read(p)
    links += [x for x in hidden_links(REPO) if x not in links]
    if links:
        die("symbolic links in the code base, refused: " + ", ".join(links[:10]))
    return out


CODE_DIRS = ("sys/core", "sys/plugins", "sys/deploy", ".github", "docker")   # C1115: docker signed too


def hidden_links(root: Path) -> list[str]:
    """C579: the links code_files never lists — to a folder (glob does not enter it) or dangling (not a file) — found
    by walking the code's folders without following links; the services' runtime folders (.deps, .bin, caches) left
    out, as code_files leaves them (the plugins Aurora forged are walked too: signed since C1145)."""
    found = [n for n in ("install.sh", "uninstall.sh", "requirements.txt", "requirements.lock", "pyproject.toml",
                         ".gitignore") if (root / n).is_symlink()]
    for top in CODE_DIRS:
        for dirpath, dirnames, filenames in os.walk(root / top):
            rel_dir = Path(dirpath).relative_to(root).as_posix()
            dirnames[:] = [d for d in dirnames if d not in sys_ethics.RUNTIME_DIRS]
            found += [f"{rel_dir}/{d}" for d in dirnames if (Path(dirpath) / d).is_symlink()]
            for name in filenames:                       # a link to a file is the snapshot's (it lists it, refused)
                p, rel = Path(dirpath) / name, f"{rel_dir}/{name}"
                if p.is_symlink() and not p.exists() and _code_name(rel):
                    found.append(rel)
    return sorted(found)


def _code_name(rel: str) -> bool:
    """A path the code's patterns would list if it were a file (a dangling link's own name)."""
    from pathlib import PurePosixPath
    return any(PurePosixPath(rel).full_match(p) for p in sys_ethics.CODE_PATTERNS) and rel not in sys_ethics.DATA_FILES


def protected(snap: dict[str, bytes]) -> tuple[str, ...]:
    """The protected files as the code being signed lists them (its sys_ethics.py, read as data), not as root's copy —
    the previous signature — does: a list that grew was signed with the old one, and the services refused to start
    until a second signature (C542, again 9 Nov)."""
    import ast
    try:
        tree = ast.parse(snap["sys/core/aurora/sys_ethics.py"])
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "PROTECTED" for t in node.targets):
                value = ast.literal_eval(node.value)
                if isinstance(value, tuple) and all(isinstance(x, str) for x in value):
                    return value
    except (KeyError, SyntaxError, ValueError):
        pass
    return tuple(sys_ethics.PROTECTED)


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _manifest() -> dict:
    try:
        return json.loads(_read(REPO / sys_ethics.MANIFEST))
    except (OSError, ValueError):
        return {}


def drift(snap: dict[str, bytes]) -> dict:
    """{"changed", "added", "removed", "protected": [files], "unsigned": reason or ""} against the owner's signature."""
    public, problem = sys_ethics.owner_public_key()
    m = _manifest()
    if not public:
        return {"unsigned": problem, "changed": [], "added": sorted(snap), "removed": [], "protected": []}
    code = m.get("code") or {}
    ok = bool(code) and sys_ethics._verify(sys_ethics._canonical(code), m.get("code_signature", ""), public) \
        and sys_ethics._verify(sys_ethics._canonical(m.get("files", {})), m.get("signature", ""), public)
    if not ok:
        return {"unsigned": "no valid signature of the owner", "changed": [], "added": sorted(snap), "removed": [],
                "protected": [f for f in sys_ethics.PROTECTED if f in snap]}
    changed = sorted(f for f in snap if f in code and code[f] != _sha(snap[f]))
    added = sorted(f for f in snap if f not in code)
    removed = sorted(f for f in code if f not in snap)
    files = m.get("files") or {}                       # the rules' own list: a protected file added to it, or one changed
    rules = protected(snap)
    newly = sorted(f for f in rules if f not in files or (f in snap and files[f] != _sha(snap[f])))
    prot = sorted(set(f for f in rules if f in changed or f in added or f in removed) | set(newly))
    unsigned = "" if not newly else "the rules' list does not cover every protected file: to sign again"
    return {"unsigned": unsigned, "changed": changed, "added": added, "removed": removed, "protected": prot}


def show(d: dict, limit: int = 0) -> int:
    """What changed since the signature. C592 (audit F8): every name — the list stopped at 40 and the owner signed the
    rest unseen (a file slipped in after 40 others). `limit`: only where nobody is asked (--yes)."""
    rows = [("✏️", f) for f in d["changed"]] + [("➕", f) for f in d["added"]] + [("➖", f) for f in d["removed"]]
    if d["unsigned"]:
        print(f"⚠️ {d['unsigned']}")
    for mark, f in rows[:limit or None]:
        # a name with control characters (a carriage return, a terminal escape) could wipe its own line: shown escaped
        print(f"  {mark} {'🔒 ' if f in d['protected'] else ''}{f if f.isprintable() else repr(f)}")
    if limit and len(rows) > limit:
        print(f"  … e altri {len(rows) - limit}")
    if d["protected"]:
        print("  🔒 = regole di Aurora (codice etico): senza firma i servizi non partono")
    return len(rows)


def forged_list() -> None:
    """Aurora's own plugins, each with what its contract lets it do (9 Nov: «senza che debba ogni volta firmare»): the
    cage holds them as they run; since C1145 their files are signed too, so only what the owner saw is published."""
    from aurora import agt_forge
    for name in sorted(sys_ethics.forged_plugins(REPO)):
        try:
            m = json.loads(_read(REPO / "sys" / "plugins" / name / "plugin.json"))
        except (OSError, ValueError):
            continue
        print(f"  🔨 {name} (di Aurora, sotto contratto): " + " · ".join(agt_forge.powers(m, "it")[:3]))


def ask(question: str, yes: bool) -> bool:
    if yes:
        return True
    if not sys.stdin.isatty():
        print(f"{question} — nessuno a cui chiederlo (aggiungi --yes)")
        return False
    return input(f"{question} [s/N] ").strip().lower() in ("s", "si", "sì", "y", "yes")


# ---- writing as root, never through a link ---------------------------------------------------------------------
def _dirfd(path: Path) -> int:
    """A folder opened through no symbolic link, one step at a time from / down. The caller closes it."""
    fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in Path(os.path.abspath(path)).parts[1:]:
            nxt = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = nxt
        return fd
    except OSError:
        os.close(fd)
        raise


def _write(path: Path, data: bytes, mode: int, owner: tuple[int, int] | None = None) -> None:
    for q in (path.parent, *path.parent.parents):
        if q.is_symlink():
            die(f"{q} is a symbolic link: refused")
    # C592 (audit F7): the check above is a moment, the write another — the folder is opened from / through no link
    # and held; the file is made, its mode and owner set on the open file, and renamed, all inside that folder
    tmp = f".{path.name}.aurora-root"
    try:
        d = _dirfd(path.parent)
    except OSError as e:
        die(f"{path.parent}: a symbolic link (or no folder) on the way: refused ({e.strerror})")
    try:
        try:
            os.unlink(tmp, dir_fd=d)
        except FileNotFoundError:
            pass
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode, dir_fd=d)
        with os.fdopen(fd, "wb") as h:
            h.write(data)
            h.flush()
            os.fchmod(fd, mode)
            if owner and os.geteuid() == 0:
                os.fchown(fd, *owner)
        os.rename(tmp, path.name, src_dir_fd=d, dst_dir_fd=d)   # a link at `path` is replaced, never followed
    finally:
        os.close(d)


def sign(snap: dict[str, bytes], yes: bool = False) -> bool:
    d = drift(snap)
    if not show(d, 40 if yes else 0):                   # asked: the whole list; --yes (a fresh copy): nobody reads it
        print("✅ tutto il codice è già firmato")
        return True
    if not ask("Firmo questi file?", yes):
        print("niente firmato")
        return False
    import sys_ethics_sign as S
    key = S.load_private(sys_ethics.PRIVATE_KEY)
    trusted, problem = sys_ethics.owner_public_key()
    if S.public_hex(key) != trusted:
        die(problem or "the private key does not match the trusted public key in /etc/aurora")
    rules = protected(snap)
    missing = [f for f in rules if f not in snap]
    if missing:
        die("protected files missing: " + ", ".join(missing))
    files = {f: _sha(snap[f]) for f in rules}
    code = {f: _sha(b) for f, b in snap.items()}
    text = json.dumps({"files": files, "signature": key.sign(sys_ethics._canonical(files)).hex(), "code": code,
                       "code_signature": key.sign(sys_ethics._canonical(code)).hex()}, indent=1) + "\n"
    st = os.stat(REPO)
    _write(REPO / sys_ethics.MANIFEST, text.encode(), 0o644, (st.st_uid, st.st_gid))
    print(f"✅ firmati {len(files)} file protetti e {len(code)} file di codice")
    return True


def signed_code_files(snap: dict[str, bytes]) -> list[str] | None:
    """C580: the code files as the sys_ethics.py just signed lists them — root's copy is the previous signature, and a
    list that grew (new CODE_PATTERNS) was signed without its new files, and `aurora-root verify` failed right after.
    Run only once the owner has signed those bytes: what root would run from its copy anyway."""
    import types
    src = snap.get("sys/core/aurora/sys_ethics.py")
    if src is None:
        return None
    mod = types.ModuleType("aurora._sys_ethics_signed")
    mod.__package__, mod.__file__ = "aurora", str(REPO / "sys/core/aurora/sys_ethics.py")
    try:
        exec(compile(src, mod.__file__, "exec"), mod.__dict__)       # noqa: S102 — signed by the owner a moment ago
        return list(mod.code_files(REPO)) if callable(getattr(mod, "code_files", None)) else None
    except Exception as e:  # noqa: BLE001 — the list of root's copy stands; said aloud
        print(f"  (elenco del codice firmato non riletto: {e}; se `aurora-root verify` fallisce, firma di nuovo)")
        return None


def sign_all(snap: dict[str, bytes], yes: bool = False) -> dict[str, bytes] | None:
    """Sign what changed; when the code just signed lists other files than root's copy did (C580), show them and sign
    once more — one command, never a second `sudo aurora-root sign`. Returns the snapshot signed, None when declined."""
    if not sign(snap, yes):
        return None
    files = signed_code_files(snap)
    if files is not None and set(files) != set(snap):
        print("La firma nuova allarga (o stringe) l'elenco del codice firmato:")
        snap = snapshot(files)
        if not sign(snap, yes):
            return None
    return snap


from aurora.sys_native_build import native as _native  # noqa: E402 — C782, moved as it was (C849)


def sync_lib(snap: dict[str, bytes]) -> int:
    """Root's copy, written from the bytes just checked against the signature; the launcher's command beside it."""
    code = (_manifest().get("code") or {})
    pick = {rel: b for rel, b in snap.items()
            if (rel.startswith("sys/core/aurora/") and rel.endswith(".py"))
            or rel in {f"sys/core/script/{s}" for s in LIB_SCRIPTS}
            or (rel.startswith("sys/core/desk/") and rel.endswith(".py"))             # N152: Aurora Desktop runs
            or (rel.startswith("sys/core/desk/library/") and rel.endswith(".json"))   # as the owner, from here
            or (rel.startswith(("sys/core/config/", "sys/core/prompts/")) and rel in code)   # C901: the plugins' data
            or (rel.startswith("sys/evidentia/") and rel.endswith((".py", ".json", ".md", ".lock")))   # Evidentia
            or (rel.startswith("sys/core/aurora/") and rel.endswith(".c"))     # C782: compiled below
            or rel == "sys/app/build.py" or rel == "sys/core/desk/attest_roots.json"   # C822; N157 3b: Google's roots
            or rel.startswith("sys/app/android/") or rel == "sys/core/webui/js/modules/brain_gray.js"}   # its icon
    wrong = [rel for rel, b in pick.items() if code.get(rel) != _sha(b)]
    if wrong:
        die("not as signed, root's copy left as it was: " + ", ".join(wrong[:10]))
    new = LIB.with_name("aurora.new")
    if new.exists():
        shutil.rmtree(new)
    for rel, b in pick.items():
        dst = new / rel
        dst.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
        dst.write_bytes(b)
        os.chmod(dst, 0o644)
    for rel in [r for r in pick if r.endswith(".c")]:
        _native(new / rel)
    # C823: the owner's signed code list beside the copy — the desktop verifier and the app's build read it there. Its
    # code_signature is checked with the owner's key first: data, but only as signed
    try:
        mraw = _read(REPO / sys_ethics.MANIFEST)
        mm = json.loads(mraw)
        public, _ = sys_ethics.owner_public_key()
        if public and sys_ethics._verify(sys_ethics._canonical(mm.get("code") or {}), mm.get("code_signature", ""), public):
            dst = new / sys_ethics.MANIFEST
            dst.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
            dst.write_bytes(mraw)
            os.chmod(dst, 0o644)
        else:
            print("  (il manifest firmato non verifica: non copiato, il verificatore del desktop rifiuta tutto)")
    except (OSError, ValueError) as e:
        print(f"  (manifest firmato non copiato: {e})")
    for p in [new, *new.rglob("*")]:
        if os.geteuid() == 0:
            os.chown(p, 0, 0, follow_symlinks=False)
        if p.is_dir():
            os.chmod(p, 0o755)
    if LIB.exists():
        shutil.rmtree(LIB)
    new.rename(LIB)
    CONF.parent.mkdir(mode=0o755, exist_ok=True)
    _write(CONF, f"{REPO}\n".encode(), 0o644, (0, 0))
    _write(SHIM, SHIM_TEXT.encode(), 0o755, (0, 0))
    try:                                                # the addresses root's firewall helper never blocks (C420)
        import sys_root_sync
        sys_root_sync.write_never(sys_root_sync.never_list())
    except Exception as e:  # noqa: BLE001 — the copy is made; the list said apart
        print(f"  (elenco degli indirizzi mai bloccati non scritto: {e})")
    return len(pick)


ROOT_UNITS = {"aurora-certs.service": "sys_cert_perms.py", "aurora-mount.service": "sys_nas_mount.py",
              "aurora-retime.service": "sys_backup_retime.py", "aurora-restore.service": "sys_restore.py",
              "aurora-evidentia-nas.service": "sys_root_evidentia_nas.py"}
EXEC = ("ExecStart=", "ExecStartPre=", "ExecStartPost=", "ExecStop=", "ExecStopPost=", "ExecReload=", "ExecCondition=")
DESK_WINDOW = (["approve"], ["trust"], ["untrust"], ["rearm"], ["target"])   # C883: all pkexec may ask (N157's window)
# C592 (audit F9): the directives the generator writes (sys_install_services) and no other. A list of what is forbidden
# missed what makes a unit root in all but name: Group=/SupplementaryGroups= (disk, shadow, docker), capabilities,
# LoadCredential= (any file of root's handed over), StandardOutput=file: (opened by root), PAMName=, a root image…
UNIT_KEYS = frozenset((
    "Description", "After", "Wants", "PartOf", "OnFailure", "WantedBy", "Type", "User", "WorkingDirectory", "Environment",
    "ExecStart", "ExecReload", "Nice", "UMask", "NoNewPrivileges", "LockPersonality", "ReadWritePaths",
    "InaccessiblePaths", "BindReadOnlyPaths", "BindPaths", "AmbientCapabilities", "CapabilityBoundingSet",  # C900
    "Delegate"))                                         # C654: the API's own cgroup subtree, a cgroup per long run
UNIT_PREFIXES = ("Protect", "Restrict", "Private", "Limit", "Memory", "CPU", "IOScheduling", "IOWeight", "Timeout",
                 "Restart", "Kill", "StartLimit", "IPAddress", "SystemCall")
UNIT_CAPS = frozenset(("CAP_NET_BIND_SERVICE",))         # Caddy's ports below 1024, nothing else


def unit_problems(snap: dict[str, bytes], folder: str = "sys/deploy/systemd/") -> list[str]:
    """C539: what the units run, checked by root before installing them: root only for its own units (one script each
    from root's copy, system Python -I); every other unit the services' account, no «+»/«!» (C1114: sys_unit_check)."""
    bad = []
    for rel, b in sorted(snap.items()):
        if not (rel.startswith(folder) and rel.endswith(".service")):
            continue
        name, text = rel.rsplit("/", 1)[1], b.decode("utf-8", "replace")
        # C592 (audit F9): read as systemd reads it — spaces around a name and its «=» are dropped by systemd, and a
        # line ending in «\» swallows the next (a «User=» that is only the tail of a comment leaves root)
        pairs = [(k.strip(), v.strip()) for k, sep, v in (x.strip().partition("=") for x in text.splitlines())
                 if sep and not k.lstrip().startswith(("#", ";"))]
        if any(x.rstrip().endswith("\\") for x in text.splitlines()):
            bad.append(f"{name}: a line continued with «\\»: refused, its directives cannot be checked")
        users = [v for k, v in pairs if k == "User"]
        cmds = [v for k, v in pairs if k + "=" in EXEC]
        unknown = sorted({k for k, _ in pairs if k not in UNIT_KEYS and not k.startswith(UNIT_PREFIXES)})
        if unknown:                                      # the generator's own directives, nothing else: a group, a
            bad.append(f"{name}: not a directive Aurora's units use: {', '.join(unknown)}")   # credential, a file of root's
        caps = {c for k, v in pairs if k in ("AmbientCapabilities", "CapabilityBoundingSet") for c in v.split()}
        if caps - UNIT_CAPS:
            bad.append(f"{name}: capabilities beyond {', '.join(sorted(UNIT_CAPS))}: {', '.join(sorted(caps - UNIT_CAPS))}")
        if name in ROOT_UNITS:
            want = f"/usr/bin/python3 -I {LIB}/sys/core/script/{ROOT_UNITS[name]}"
            if users not in ([], ["root"]) or not cmds or any(c != want and not c.startswith(want + " ") for c in cmds):
                bad.append(f"{name}: root runs only {want}")
            env = {v for k, v in pairs if k == "Environment"}
            if env - {f"INSTALL_ROOT={REPO}", f"AURORA_ENV_FILE={REPO / '.env'}"} or caps:
                bad.append(f"{name}: root's environment is only this installation's folder and .env, no capability")
            continue
        why = U.account_problem(users[0], REPO / "sys" / "status", REPO) if len(users) == 1 and os.geteuid() == 0 else ""
        if len(users) != 1 or users[0] in ("root", "0", "") or users[0].isdigit() or why:   # C1114: the account itself
            bad.append(f"{name}: User= must name the services' account, never root {why}".rstrip())
        bad += U.pull_problems(name, pairs)                  # C1114: only Aurora's units pulled in or started
        if any(set(c[:len(c) - len(c.lstrip("@-:+!"))]) & {"+", "!"} for c in cmds):   # systemd's prefixes, any order
            bad.append(f"{name}: a command asks for root's rights (+ or !)")
    return bad


def show_unit_diff(snap: dict[str, bytes], folder: str = "sys/deploy/systemd/", live: Path = Path("/etc/systemd/system"),
                   limit: int = 200) -> int:
    """C539: each unit's diff against the installed one; C1114: root's scripts and polkit first, every change named."""
    import difflib
    out, names = [], []
    for rel, b in sorted(snap.items(), key=lambda x: (not x[0].endswith((".sh", ".rules")), x[0])):
        if not rel.startswith(folder):
            continue
        name = rel.rsplit("/", 1)[1]
        dst = LIB / rel if name.endswith(".sh") else Path("/etc/polkit-1/rules.d/50-aurora.rules") \
            if name == "50-aurora.rules" else live / name
        try:
            old = dst.read_text(encoding="utf-8").splitlines()
        except OSError:
            old = []
        d = list(difflib.unified_diff(old, b.decode("utf-8", "replace").splitlines(), str(dst), name, lineterm="", n=1))
        names, out = names + ([("🛡️ " if name.endswith((".sh", ".rules")) else "") + name] if d else []), out + d
    if out:
        print("Cosa cambia root (" + ", ".join(names) + "):")
        print("\n".join(out[:limit]) + (f"\n… altre {len(out) - limit} righe" if len(out) > limit else ""))
    else:
        print("  unit: nessuna differenza da quelle installate")
    return len(out)


SUDOERS, SUDOERS_KEEP = Path("/etc/sudoers.d"), {"aurora-nft"}


def old_sudoers(yes: bool, folder: Path | None = None) -> list[str]:
    """C574: the sudo fragments the first Aurora left (aurora-services, aurora-agi…; v2's restarts go through polkit,
    its firewall through aurora-nft): shown whole, removed only on the owner's own «s» — never with --yes, a rule
    of sudo is not removed unseen. Then visudo checks what remains."""
    folder = folder or SUDOERS
    old = sorted(p for p in folder.glob("aurora*") if p.name not in SUDOERS_KEEP and p.is_file() and not p.is_symlink())
    if not old:
        return []
    print("Frammenti sudo lasciati dalla prima Aurora (la v2 non li usa: riavvii con polkit, firewall con aurora-nft):")
    for p in old:
        print(f"--- {p}")
        print(p.read_text(encoding="utf-8", errors="replace").rstrip())
    if yes:
        print("  (con --yes non li tolgo: lancia il comando senza --yes per rispondere tu)")
        return []
    if not ask("Li tolgo?", False):
        return []
    for p in old:
        p.unlink()
    if shutil.which("visudo"):
        ok = subprocess.run(["visudo", "-c"], capture_output=True).returncode == 0
        print("  visudo: " + ("✅ le regole rimaste sono valide" if ok else "⚠️ controlla /etc/sudoers.d con visudo -c"))
    return [p.name for p in old]


def install(step: str, extra: list[str], yes: bool) -> int:
    if step not in STEPS and step != "desk" and step not in ADDONS:
        die(f"install: one of {', '.join(STEPS)}, desk, {', '.join(ADDONS)}")
    snap = snapshot()
    d = drift(snap)
    if d["changed"] or d["added"] or d["removed"] or d["unsigned"]:
        print("Prima di installare, il codice cambiato dall'ultima firma:")
        snap = sign_all(snap, yes)
        if snap is None:
            return 1
    print(f"  copia di root: {sync_lib(snap)} file")
    if step == "desk":                                  # N152: launcher, login unit, menu entry, icon (sys_root_desk)
        import sys_root_desk
        return sys_root_desk.main("install", _write, yes)
    if step in ADDONS:     # Evidentia: account, venv, unit (27 Nov; --nas smb://…, R22); the slicer (N180 C: --version)
        return __import__(ADDONS[step]).main("install", _write, REPO, yes, extra)
    if step == "systemd":
        bad = unit_problems(snap)
        if bad:
            die("unit refused (C539): " + "; ".join(bad))
        if show_unit_diff(snap) and not ask("Installo queste unit?", yes):
            return 1
        old_sudoers(yes)
    folder = STEPS[step] + "/"
    work = Path(tempfile.mkdtemp(prefix="aurora-root-"))
    try:
        for rel, b in snap.items():
            if rel.startswith(folder):
                dst = work / rel[len(folder):]
                dst.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                dst.write_bytes(b)
                os.chmod(dst, 0o755 if b.startswith(b"#!") else 0o644)
        if not (work / "install.sh").exists():
            die(f"{folder}install.sh not in the signed code")
        env = {**os.environ, "INSTALL_ROOT": str(REPO), "AURORA_DEPLOY": str(work), "AURORA_LIB": str(LIB)}
        return subprocess.run(["bash", str(work / "install.sh"), *extra], env=env, cwd="/").returncode
    finally:
        shutil.rmtree(work, ignore_errors=True)


def status() -> int:
    snap = snapshot()
    d = drift(snap)
    ok, reason = sys_ethics.integrity(REPO)
    print(f"Aurora: {REPO}")
    print(f"regole (codice etico): {'✅' if ok else '✗'} {reason}")
    n = show(d)
    print("codice: " + ("✅ tutto come firmato" if not n else f"{n} file da firmare (sudo aurora-root sign)"))
    print("plugin scritti da Aurora (girano col loro contratto; firmati per essere pubblicati, C1145):")
    forged_list()
    print(f"copia di root: {'✅ ' + str(LIB) if LIB.is_dir() else '✗ assente'}; comando: "
          f"{'✅ ' + str(SHIM) if SHIM.exists() else '✗ assente'}")
    return 0


def verify(export: str = "") -> int:
    """C556: 0 only when every file is as the owner signed it, read by root's copy, never by the folder's (before his
    scripts run its code as him). C1116: `export`, his empty 0700 folder, gets the very bytes checked (sys_root_export)."""
    snap = snapshot()
    d = drift(snap)
    ok, reason = sys_ethics.integrity(REPO)
    if not ok:
        print(f"✗ regole: {reason}")
    (venv := sys_venv_modes.refusal(REPO)) and print(venv)   # C876: the .venv the owner runs, never the services'
    if show(d) or not ok:
        print("✗ codice non come firmato: sudo aurora-root sign (guarda la lista prima di dire «s»)")
        return 1
    print("✅ codice come firmato" if not venv else "✗ .venv da sistemare prima di eseguire il codice della cartella")
    if export and not venv:
        __import__("sys_root_export").export(Path(export), {**snap, sys_ethics.MANIFEST: _read(REPO / sys_ethics.MANIFEST)}, REPO, die)
    return 1 if venv else 0


def _signed_run(cmd: list[str], yes: bool, seen: list | None = None) -> int:
    """C556: a script of root's (the account's, the GPU's) run from root's copy as just signed, never from the folder.
    `seen`: its output's lines are also kept there (still printed as they come)."""
    snap = snapshot()
    d = drift(snap)
    if (d["changed"] or d["added"] or d["removed"] or d["unsigned"]) and not sign(snap, yes):
        return 1
    print(f"  copia di root: {sync_lib(snap)} file")
    if seen is None:
        return subprocess.run(cmd, cwd=str(REPO), env={**os.environ, "INSTALL_ROOT": str(REPO)}).returncode
    p = subprocess.Popen(cmd, cwd=str(REPO), env={**os.environ, "INSTALL_ROOT": str(REPO)}, stdout=subprocess.PIPE, text=True)
    for line in p.stdout:
        print(line, end="", flush=True)
        seen.append(line)
    return p.wait()


def main(argv: list[str]) -> int:
    yes = "--yes" in argv
    args = [a for a in argv if a != "--yes"]
    action = args[0] if args else "status"
    if os.environ.get("PKEXEC_UID") and (yes or action != "desk" or args[1:2] not in DESK_WINDOW):   # C883 (N176 L1)
        die("pkexec: solo desk approve|trust|untrust|rearm|target, mai --yes (il resto con sudo aurora-root dal terminale)")
    if action in ("status", "check"):
        return status()
    if action == "verify":
        if args[1:] and (args[1] != "--export" or len(args) != 3):
            die("verify [--export DIR]")
        return verify(args[2]) if args[1:] else verify()
    if SHIM.exists() and not HERE.is_relative_to(LIB):   # root never runs the writable tree's copy (audit, 10 Nov)
        die(f"usa: sudo aurora-root {action} — questa copia sta nella cartella che i servizi possono scrivere")
    if os.geteuid() != 0:
        die("con sudo: la chiave del proprietario è di root (sudo aurora-root …)")
    if action == "setup":
        import sys_ethics_sign as S
        if not sys_ethics.PRIVATE_KEY.exists():
            S.keygen(sys_ethics.PRIVATE_KEY, False)
        snap = snapshot()
        if not sign(snap, yes):
            return 1
        print(f"  copia di root: {sync_lib(snap)} file; da ora: sudo aurora-root …")
        if "--exempt" in args:                         # the installer's choice: this machine exempt from level B
            sys.argv = ["sys_ethics_sign.py", "exempt"]
            return S.main()
        return 0
    if action == "sign":
        snap = sign_all(snapshot(), yes)
        if snap is None:
            return 1
        print(f"  copia di root: {sync_lib(snap)} file")
        from aurora import plg_rootvenv_build             # C849: the signed plugins' own venv, from the owner's .venv
        plg_rootvenv_build.after_sign(REPO, snap, LIB.with_name("aurora-venv"))
        return 0
    if action == "install":
        if len(args) < 2:
            die("install: systemd, nft or tunnel")
        return install(args[1], args[2:], yes)
    if action == "uninstall":
        if args[1:2] and args[1] in ADDONS:             # Evidentia: its archive stays the owner's; the slicer: --system only
            return __import__(ADDONS[args[1]]).main("uninstall", _write, REPO, yes)
        if args[1:2] != ["desk"]:
            die(f"uninstall: desk, {', '.join(ADDONS)}")
        import sys_root_desk                            # root's copy: what install desk wrote, and nothing else
        return sys_root_desk.main("uninstall", _write, yes)
    if action == "app":                                 # C822: the app built and signed from root's copy, as the owner
        rest = [a for a in args[2:] if a != "--new-signer"]   # N157 3b: the owner accepts a signer that changed
        if args[1:2] != ["build"] or not (rest in ([], ["--dist"]) or (len(rest) == 2 and rest[0] == "--to")):
            die("app: build [--to DIR | --dist] [--new-signer]")
        owner = os.environ.get("SUDO_USER", "")
        if not owner or owner == "root":
            die("app build: from the owner's terminal, with sudo (the key and the tools are the owner's)")
        import pwd
        home = pwd.getpwnam(owner).pw_dir
        seen: list[str] = []
        rc = _signed_run(["/usr/sbin/runuser", "-u", owner, "--", "/usr/bin/env", "-i", "PATH=/usr/bin:/bin",
                          f"HOME={home}", "LANG=C.UTF-8", "/usr/bin/python3", "-I", "-B",
                          str(LIB / "sys" / "app" / "build.py"), "--home", str(REPO / "sys" / "app"), *rest], yes, seen)
        if rc == 0:                                     # N157 3b: the signer, read inside the build's private folder
            import sys_root_desk
            sys_root_desk.record_signer(_write, seen, "--new-signer" in args)
        return rc
    if action == "desk":                                # N157: `desk pair` (the verifier's key), `desk phone` (its key)
        if args[1:2] in DESK_WINDOW or args[1:2] == ["apps"]:   # N157: the window (pkexec); N178 apps: sudo only
            import sys_root_desk_trust
            return sys_root_desk_trust.main(args[1:], _write, REPO, LIB)
        if args[1:2] not in (["pair"], ["phone"]):
            die("desk: pair [--allow DIR] | phone | approve OS/PROGRAM/NAME [--replace] | trust ID --per-day N | untrust ID | rearm | target desktop on|off | apps list|add PATH|remove PATH")
        import sys_root_desk
        if args[1] == "phone":
            return sys_root_desk.main("phone", _write, yes, [str(REPO)])
        return sys_root_desk.main("pair", _write, yes, args[2:])
    if action == "restore":                             # C538: root's copy of the restore, the system's Python, data only
        script = LIB / "sys" / "core" / "script" / "sys_restore.py"
        if not script.is_file():
            die("root's copy has no restore yet: sudo aurora-root sign first")
        return subprocess.run(["/usr/bin/python3", "-I", str(script), *args[1:]], cwd=str(REPO),
                              env={**os.environ, "INSTALL_ROOT": str(REPO)}).returncode
    if action == "account":
        # the owner's --yes (./install.sh --yes, unattended) reaches the account's own root steps (install systemd):
        # without it the units it writes were never signed and the install stopped (CI, 12 Nov, after C592)
        return _signed_run(["/usr/bin/python3", "-I", str(LIB / "sys/core/script/sys_service_account.py"), *args[1:],
                            *(["--yes"] if yes else [])], yes)
    if action == "nvidia":
        # its --yes is the GPU script's («install without asking»), never a signature without the owner's «s»
        return _signed_run(["bash", str(LIB / "sys/core/script/sys_nvidia.sh"), *args[1:], *(["--yes"] if yes else [])], False)
    if action in ("exempt", "private-cloud", "verify-key", "keygen", "revoke"):     # revoke: C741
        import sys_ethics_sign as S
        sys.argv = ["sys_ethics_sign.py", *args]
        return S.main()
    die(f"unknown: {action} (status, verify, sign, install, uninstall, desk, app, restore, account, nvidia, exempt, private-cloud, " "verify-key, keygen, setup)")
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
