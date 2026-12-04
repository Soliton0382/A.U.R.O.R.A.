# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""What a restore asked from the WebUI may write (C899, N176 M4 — the owner's default of 4 Dec, his to change).

Root's restore (aurora-restore → sys_restore.py --from-request) acts on a request the services' account writes, and the
API that checks the admin's password and code holds the backup's key: a compromised account could forge a snapshot
and ask root to put back what it cannot write itself — an app signing key of its own in sys/app/keys, an older signed
MANIFEST, a .env that steers root's oneshots. Now a request restores past the account's own reach only with a
confirmation root can check itself:
  - the owner's paired phone signed it (the key root keeps from the desk pairing, /etc/aurora/desk/app_key.pem:
    ECDSA P-256 over the request's canonical bytes, within 10 minutes, its nonce never seen before); or
  - the owner typed it: `sudo aurora-root restore --apply …` (a terminal, RIPRISTINA), which this gate never limits.
A plain request from the page restores only what the account could write anyway; the rest stays in the stage, said.
«Past the account's reach»: the fixed list below, and any path whose folder (or the file itself) the account's user
and groups may not write by its mode bits (root's, the owner's alone).

Also here, moved from sys_restore (the size rule, no change): read_request, the request's file and the snapshot's name.
"""
from __future__ import annotations

import base64
import json
import os
import re
import stat
import time
from pathlib import Path

ALWAYS = (".env", "sys/core/ethics/MANIFEST.json", "sys/app/keys")   # never on a plain request, whatever the modes
PHONE_KEY = Path("/etc/aurora/desk/app_key.pem")
SEEN = Path("/var/lib/aurora-restore/seen.json")
MAX_AGE = 600
REQUEST = "restore-request.json"
SNAP = re.compile(r"^(latest|\d{8}-\d{6})$")
NONCE = re.compile(r"^[0-9a-f]{32,64}$")


def account(cfg) -> tuple[int, set[int]]:
    """The services' account as root sees it: the owner of the state folder, with its groups."""
    import pwd
    uid = cfg.path("AURORA_STATUS_DIR").stat().st_uid
    try:
        pw = pwd.getpwuid(uid)
        gids = set(os.getgrouplist(pw.pw_name, pw.pw_gid))
    except KeyError:
        gids = set()
    return uid, gids


def _may_write(st: os.stat_result, uid: int, gids: set[int]) -> bool:
    if st.st_uid == uid:
        return bool(st.st_mode & stat.S_IWUSR)
    if st.st_gid in gids:
        return bool(st.st_mode & stat.S_IWGRP)
    return bool(st.st_mode & stat.S_IWOTH)


def beyond(root: Path, rel: str, who: tuple[int, set[int]]) -> bool:
    """True when `rel` (inside `root`) is past what the account may write itself: the fixed list, or the file or the
    nearest folder that exists on its way not writable by the account (no link followed: lstat)."""
    if any(rel == a or rel.startswith(a + "/") for a in ALWAYS):
        return True
    uid, gids = who
    p = root / rel
    try:
        st = os.lstat(p)
        if not stat.S_ISDIR(st.st_mode) and not _may_write(st, uid, gids):
            return True
    except FileNotFoundError:
        pass
    q = p.parent
    while True:
        try:
            st = os.lstat(q)
            break
        except FileNotFoundError:
            q = q.parent
    return not stat.S_ISDIR(st.st_mode) or not _may_write(st, uid, gids)


def message(r: dict) -> bytes:
    """What the phone signs: the request's own fields, canonical."""
    keep = {k: r.get(k) for k in ("kind", "snapshot", "parts", "users", "nonce", "signed_at")}
    return json.dumps(keep, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def confirmed(r: dict, key_path: Path = PHONE_KEY, seen: Path = SEEN, now: float | None = None) -> bool:
    """The owner's paired phone signed this very request, lately, once. Anything missing or wrong: False (a plain
    request), never an error."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    nonce, sig, at = str(r.get("nonce") or ""), str(r.get("phone_sig") or ""), r.get("signed_at")
    now = time.time() if now is None else now
    if not NONCE.match(nonce) or not sig or not isinstance(at, (int, float)) or not 0 <= now - at <= MAX_AGE:
        return False
    try:
        key = serialization.load_pem_public_key(key_path.read_bytes())
        key.verify(base64.b64decode(sig, validate=True), message(r), ec.ECDSA(hashes.SHA256()))
    except (OSError, ValueError, TypeError, InvalidSignature):
        return False
    try:
        used = json.loads(seen.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        used = []
    if not isinstance(used, list) or nonce in used:
        return False
    seen.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    tmp = seen.with_suffix(".tmp")
    tmp.write_text(json.dumps((used + [nonce])[-200:]), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(seen)
    return True


def read_request(cfg, max_age: float = MAX_AGE) -> dict:
    """The request, checked; ValueError for anything else. Removed once read. «confirmed»: True only when the owner's
    phone signed it (C899)."""
    from aurora import sys_backup_parts
    folder = cfg.path("AURORA_STATUS_DIR") / "backup"
    f = folder / REQUEST
    fd = os.open(f, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > 4096 or st.st_uid != folder.stat().st_uid or st.st_mode & 0o022:
            raise ValueError("the request is not a small file of Aurora's own, writable by her alone")
        raw = os.read(fd, 4097)
    finally:
        os.close(fd)
        f.unlink(missing_ok=True)                       # once: a request is never run twice
    r = json.loads(raw)
    kind = r.get("kind")
    snap = str(r.get("snapshot", ""))
    if kind not in ("aurora", "evidentia") or not SNAP.match(snap):
        raise ValueError("a request: kind aurora or evidentia, and a snapshot's name")
    if not isinstance(r.get("at"), (int, float)) or not 0 <= time.time() - r["at"] <= max_age:
        raise ValueError("the request is older than 10 minutes: ask again from the page")
    parts = sys_backup_parts.chosen(",".join(r["parts"])) if r.get("parts") else ()
    users = tuple(str(u) for u in r.get("users") or ())
    from aurora.sys_users_groups import NAME
    if any(not NAME.match(u) for u in users):
        raise ValueError("a user's name: lowercase letters, digits, _ and -")
    out = {"kind": kind, "snapshot": snap, "parts": parts, "users": users, "by": str(r.get("by", ""))[:64]}
    return {**out, "confirmed": True} if r.get("phone_sig") and confirmed(r) else out
