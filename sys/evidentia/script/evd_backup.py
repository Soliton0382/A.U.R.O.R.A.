# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Evidentia's own backup (owner, 27 Nov: «un backup apposito per evidentia così resta una cosa separata… va nel medesimo
percorso impostato per i backup di aurora, usa la stessa metodologia ma è una cosa a sé»).

The same method as Aurora's (aurora/sys_backup: AES-256-GCM in 4 MiB frames, blobs named by an HMAC of their content
so an unchanged file is never written twice, SQLite copied with its own backup API, daily/weekly/monthly retention, a
sample of blobs decrypted after every run, restore only into an empty folder), but its own: its key
(/etc/aurora/evidentia-backup.key, root's; a recovery code shown once at install), its folder
(<Aurora's backup destination>/evidentia), its state (/var/lib/evidentia-backup), its unit and timer. Run by root from
root's signed copy: the destination may be the NAS mounted for Aurora, where only Aurora's user may write; the archive
is read only. Aurora sees the status only (/var/lib/evidentia-api/backup.json: when, how many, ok), never a file name.

    evd_backup.py run | verify [--full] | status | restore <empty folder> [snapshot] | apply <snapshot>
                  (restore and apply: [--user NAME]… [--owner] — only those archives, R15)

`apply` (owner, 27 Nov: a restore from the WebUI too) puts a snapshot in place of the live archive: restored beside it,
Evidentia's service stopped, today's archive moved aside (<archive>.before-restore-<time>, never deleted), the restored
one in its place with the archive's owner and group, the service started again; a failure puts all back."""
from __future__ import annotations

import fcntl
import json
import os
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

LIB = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(LIB / "sys" / "core"))
from aurora import sys_backup_pieces as P  # noqa: E402 — N174: a large file in pieces
from aurora import sys_backup as B  # noqa: E402 — the engine's pieces (pure functions; Aurora's own backup untouched)
from aurora.sys_backup_crypto import _subkeys, blob_ad, decrypt_stream  # noqa: E402

ENV = Path(os.environ.get("EVD_BACKUP_ENV") or "/etc/aurora/evidentia.env")
STATE = Path(os.environ.get("EVD_BACKUP_STATE") or "/var/lib/evidentia-backup")
STATUS = Path(os.environ.get("EVD_BACKUP_STATUS") or "/var/lib/evidentia-api/backup.json")


class Log:
    def info(self, *a): print(a[0] % a[1:] if len(a) > 1 else a[0], flush=True)
    warning = info


def settings() -> dict:
    out = {}
    for line in ENV.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def key(s: dict) -> bytes:
    raw = Path(s["EVD_BACKUP_KEY_FILE"]).read_bytes()
    if len(raw) != 32:
        raise SystemExit("evidentia backup: the key is not 32 bytes")
    return raw


def dest(s: dict) -> Path:
    d = Path(s["EVD_BACKUP_DIR"])
    if not d.parent.is_dir():
        raise SystemExit(f"evidentia backup: {d.parent} is not there (the NAS asleep, the disk not mounted): next run")
    d.mkdir(mode=0o700, exist_ok=True)
    return d


USERS = "_users"                 # R15: the other users' archives inside a snapshot, _users/<user>/<their files>


def files(data: Path):
    for p in sorted(data.rglob("*")):
        if p.is_file() and not p.is_symlink() and not p.name.endswith((".lock", "-shm", "-wal", ".tmp", ".part")):
            yield str(p.relative_to(data)), p


def archives(s: dict) -> Path:
    return Path(s.get("EVD_ARCHIVE_DIR") or "/var/lib/evidentia")


def all_files(s: dict):
    """The owner's archive as before (its files at the snapshot's top), then each other user's under _users/<user>/."""
    import re
    data = Path(s["EVD_DATA_DIR"])
    yield from files(data)
    root = archives(s)
    if not root.is_dir():
        return
    for u in sorted(root.iterdir()):
        d = u / "data"
        if re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,31}", u.name) and d.is_dir() and not d.is_symlink() \
                and d.resolve() != data.resolve():
            for rel, p in files(d):
                yield f"{USERS}/{u.name}/{rel}", p


def _wanted(rel: str, users) -> bool:
    """users None: all; else the names wanted, «» for the owner's archive."""
    if users is None:
        return True
    parts = rel.split("/")
    return parts[1] in users if parts[0] == USERS and len(parts) > 2 else "" in users


def _snapshot_names() -> list[str]:
    """The copies kept, newest first (their times only): Aurora cannot list the backup's folder, root's alone."""
    try:
        return [p.stem for p in reversed(B.snapshots(Path(settings()["EVD_BACKUP_DIR"])))]
    except (OSError, KeyError):
        return []


def _status(out: dict) -> None:
    """C1082 (audit 26 Dec): written as root in a folder others may write — through no link (dir fd, O_EXCL|O_NOFOLLOW,
    fchmod/fchown on the open file, rename by fds)."""
    STATUS.parent.mkdir(exist_ok=True)
    body = json.dumps({k: out.get(k) for k in ("ok", "snapshot", "files", "bytes", "new_blobs", "bytes_written",
                                               "pruned_snapshots", "checked_blobs", "seconds", "error")}
                      | {"at": time.time(), "snapshots": _snapshot_names()})
    tmp = f".{STATUS.name}.tmp"
    d = os.open(STATUS.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for old in (tmp, STATUS.with_suffix(".tmp").name):   # unlink takes a link away, never its target
            try:
                os.unlink(old, dir_fd=d)
            except FileNotFoundError:
                pass
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o640, dir_fd=d)
        with os.fdopen(fd, "w") as h:
            h.write(body)
            os.fchmod(h.fileno(), 0o640)
            try:
                import grp
                os.fchown(h.fileno(), 0, grp.getgrnam("evidentia-api").gr_gid)
            except (KeyError, OSError):   # C968: EINVAL, not EPERM, where the ids are not mapped (a user namespace: the
                pass                      # caged suite of a self-repair sandbox) — every backup test failed there
        os.rename(tmp, STATUS.name, src_dir_fd=d, dst_dir_fd=d)
    finally:
        os.close(d)


def run() -> dict:
    s = settings()
    data, d = Path(s["EVD_DATA_DIR"]), dest(s)
    enc, idkey = _subkeys(key(s))
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = open(STATE / "run.lock", "a+")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("evidentia backup: already running") from None
    t0, stamp = time.time(), datetime.now().strftime("%Y%m%d-%H%M%S")
    cache_f = STATE / "cache.json"
    try:
        cache = json.loads(cache_f.read_text()) if cache_f.exists() else {}
    except ValueError:
        cache = {}
    new_cache, entries, n_new, bytes_new, bytes_all = {}, [], 0, 0, 0
    tmpdir = Path(tempfile.mkdtemp(prefix="evd-backup-", dir=str(STATE)))
    log = Log()
    try:
        for rel, p in all_files(s):
            st = p.stat()
            sig = f"{st.st_size}:{st.st_mtime_ns}"
            source, made = p, None
            wal = p.with_name(p.name + "-wal")
            if wal.exists():                            # a write lands in the journal first: its size and time too
                w = wal.stat()
                sig += f":{w.st_size}:{w.st_mtime_ns}"
            # the corpus is ~10 GB and changes only when a collection is read in: copied and hashed every night for
            # nothing. An unchanged database (file and journal) keeps its blob, as any other file.
            if cache.get(rel, [None])[0] == sig and P.present(d, cache[rel][1]):
                bid, nb, nw = cache[rel][1], 0, 0
            elif B._is_sqlite(p):
                made = source = B._sqlite_copy(p, tmpdir)
                bid, nb, nw = P.store(source, d, idkey, enc, log)    # N174: the changed pieces only
            else:
                bid, nb, nw = P.store(source, d, idkey, enc, log)
            new_cache[rel] = [sig, bid]
            size = source.stat().st_size
            bytes_all += size
            n_new, bytes_new = n_new + nb, bytes_new + nw
            entries.append([rel, size, int(st.st_mtime), st.st_mode & 0o777, bid])
            if made:
                made.unlink()
        snap = {"version": 2, "created": stamp, "kind": "evidentia", "root": str(data), "files": entries}
        B._write_atomic(d / "snapshots" / f"{stamp}.snap", B.seal_snapshot(snap, enc))   # C841: name and kind bound
        B._write_atomic(cache_f, json.dumps(new_cache).encode())
        from aurora import sys_backup_layer           # the installation's own layer, beside the snapshots, as Aurora's,
        sys_backup_layer.export(d, enc)               # with its manifest's HMAC from this backup's key (C846)
    finally:
        for f in tmpdir.glob("*"):
            f.unlink()
        tmpdir.rmdir()
    pruned, freed = prune(s, d, enc)
    checked = verify(sample=20)
    out = {"ok": True, "snapshot": stamp, "files": len(entries), "bytes": bytes_all, "new_blobs": n_new,
           "bytes_written": bytes_new, "pruned_snapshots": pruned, "freed_blobs": freed, "checked_blobs": checked,
           "seconds": round(time.time() - t0, 1)}
    _status(out)
    lock.close()
    return out


def prune(s: dict, d: Path, enc: bytes) -> tuple[int, int]:
    snaps = B.snapshots(d)
    kept = B.keep([p.stem for p in snaps], int(s.get("EVD_BACKUP_KEEP_DAILY", 7)), int(s.get("EVD_BACKUP_KEEP_WEEKLY", 4)),
                  int(s.get("EVD_BACKUP_KEEP_MONTHLY", 6)))
    gone = 0
    for p in snaps:
        if p.stem not in kept:
            p.unlink()
            gone += 1
    used = set()
    for p in B.snapshots(d):
        used |= {b for e in B.read_snapshot(p, enc)["files"] for b in P.blobs_of(e[4])}
    freed = 0
    for b in (d / "blobs").glob("*/*"):
        if b.name.endswith(".part") or b.name not in used:
            try:
                b.unlink()
                freed += 1
            except OSError:
                pass
    return gone, freed


def verify(sample: int | None = 20) -> int:
    """Decrypt blobs (a sample, or all with --full): a damaged one, or one whose content is not its name, fails the run.
    C782 (29 Nov): the plaintext went into an io.BytesIO — the whole blob in memory, 10 GB when the sample drew the
    corpus (peaks of 9.9–15.1 GB in the unit's journal). Hashed as it is read, as Aurora's verify."""
    import hashlib
    import hmac
    import random
    s = settings()
    d = Path(s["EVD_BACKUP_DIR"])
    enc, idkey = _subkeys(key(s))
    blobs = [b for b in (d / "blobs").glob("*/*") if not b.name.endswith(".part")]
    pick = blobs if sample is None else random.sample(blobs, min(sample, len(blobs)))
    for b in pick:
        h = hmac.new(idkey, digestmod=hashlib.sha256)

        class _Sink:
            def write(self, chunk):
                h.update(chunk)
        try:
            with open(b, "rb") as src:
                decrypt_stream(src, _Sink(), enc, blob_ad(b.name))  # C841: a blob opens only under its own name
        except B.BackupError as e:
            raise SystemExit(f"evidentia verify: a blob does not match its content ({b.name[:12]}: {e})") from None
        if h.hexdigest() != b.name:
            raise SystemExit(f"evidentia verify: a blob does not match its content ({b.name[:12]})")
    return len(pick)


def restore(into: Path, snapshot: str = "latest", users=None) -> dict:
    """Into an EMPTY folder only, never over the live archive; each file decrypted and checked."""
    s = settings()
    d = Path(s["EVD_BACKUP_DIR"])
    enc, idkey = _subkeys(key(s))
    if into.exists() and any(into.iterdir()):
        raise SystemExit(f"evidentia restore: {into} is not empty")
    if into.resolve() == Path(s["EVD_DATA_DIR"]).resolve():
        raise SystemExit("evidentia restore: never over the live archive")
    snaps = B.snapshots(d)
    if not snaps:
        raise SystemExit("evidentia restore: no snapshot")
    path = snaps[-1] if snapshot == "latest" else d / "snapshots" / f"{snapshot}.snap"
    snap = B.read_snapshot(path, enc)                  # C841: format 1 by its inner name, format 2 by its frames
    into.mkdir(mode=0o700, parents=True, exist_ok=True)
    n = 0
    for rel, size, mtime, mode, bid in snap["files"]:
        if not _wanted(rel, users):
            continue
        target = (into / rel).resolve()
        if into.resolve() not in target.parents:
            raise SystemExit(f"evidentia restore: a path outside the folder in the snapshot: {rel}")
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "wb") as dst:
            P.restore(d, bid, dst, enc, idkey, rel)            # a whole blob or its pieces, each checked (N174)
        os.chmod(target, mode & 0o770)
        os.utime(target, (mtime, mtime))
        n += 1
    return {"snapshot": snap["created"], "files": n, "into": str(into)}


def apply(snapshot: str, run=None, users=None) -> dict:
    """The snapshot in place of the live archives (see the module's text): all of them, or only the users named
    («» the owner's). As root only."""
    import shutil
    import subprocess
    run = run or subprocess.run
    if not (snapshot == "latest" or (len(snapshot) == 15 and snapshot[8] == "-" and snapshot.replace("-", "").isdigit())):
        raise SystemExit(f"evidentia apply: {snapshot!r} is not a snapshot's name")
    s = settings()
    data = Path(s["EVD_DATA_DIR"]).resolve()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    stage, aside = data.with_name(f".{data.name}.restore-{stamp}"), data.with_name(f"{data.name}.before-restore-{stamp}")
    st = data.stat()
    out = restore(stage, snapshot, users)
    for p in [stage, *stage.rglob("*")]:            # the archive's owner and group, as before
        os.chown(p, st.st_uid, st.st_gid, follow_symlinks=False)
    os.chmod(stage, st.st_mode & 0o7777)
    theirs = stage / USERS                          # the other users' archives: set apart before the owner's swap
    others = stage.with_name(stage.name + ".users")
    if theirs.is_dir():
        theirs.rename(others)
    owner_back = users is None or "" in users
    swapped, asides = [], []
    run(["systemctl", "stop", "evidentia-api.service"], check=False)
    try:
        if owner_back:
            data.rename(aside)
            swapped.append((aside, data))
            stage.rename(data)
            asides.append(str(aside))
        if others.is_dir():
            root = archives(settings())
            for u in sorted(others.iterdir()):
                live, old = root / u.name / "data", root / u.name / f"data.before-restore-{stamp}"
                (root / u.name).mkdir(mode=0o2770, exist_ok=True)
                os.chown(root / u.name, st.st_uid, st.st_gid)
                if live.exists():
                    live.rename(old)
                    swapped.append((old, live))
                    asides.append(str(old))
                (u / "data").rename(live) if (u / "data").is_dir() else u.rename(live)
    except OSError:
        for old, live in reversed(swapped):         # all put back as it was
            if old.exists() and not live.exists():
                old.rename(live)
        run(["systemctl", "start", "evidentia-api.service"], check=False)
        raise
    run(["systemctl", "start", "evidentia-api.service"], check=False)
    shutil.rmtree(stage, ignore_errors=True)
    shutil.rmtree(others, ignore_errors=True)
    return {**out, "into": str(data), "aside": ", ".join(asides)}


def _users_of(argv: list[str]):
    """--user NAME (repeatable) and --owner: only those archives; neither: all of them."""
    names = [argv[i + 1] for i, a in enumerate(argv[:-1]) if a == "--user"] + ([""] if "--owner" in argv else [])
    return set(names) if names else None


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else ""
    try:
        if cmd == "run":
            out = run()
        elif cmd == "verify":
            out = {"checked_blobs": verify(None if "--full" in argv else 20)}
        elif cmd == "status":
            out = json.loads(STATUS.read_text()) if STATUS.exists() else {"ok": None}
        elif cmd == "apply" and len(argv) > 2:
            out = apply(argv[2], users=_users_of(argv))
        elif cmd == "restore" and len(argv) > 2:
            out = restore(Path(argv[2]), argv[3] if len(argv) > 3 and not argv[3].startswith("--") else "latest",
                          users=_users_of(argv))
        else:
            print(__doc__)
            return 2
    except Exception as e:                              # C780: a failed night said in the status too, not only the journal
        if cmd == "run":
            try:
                _status({"ok": False, "error": f"{type(e).__name__} (the journal says which file)"})   # never a name
            except OSError:
                pass                                    # the journal still has it
        raise
    except SystemExit as e:
        if cmd == "run":
            _status({"ok": False, "error": str(e)})
        raise
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
