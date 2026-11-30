# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The owner's data, copied every night to another disk, encrypted, deduplicated, checked.

What is copied: the vault and its index (knowledge and memory), the status folder (routines, approvals, devices,
model choices, push), the user folder (documents, uploads, images, projects), .env, the plugins (also those Aurora
built), the exemption and the code signature of this installation. Not copied: models, venv, runtime, logs,
sandboxes: they come back with the installer.

    <AURORA_BACKUP_DIR>/blobs/ab/<id>        one file's content, AES-256-GCM in 4 MiB frames; id = HMAC of the content,
                                             so a file that did not change is never written twice (25 GB once); a file
                                             of 64 MiB or more is kept as 4 MiB pieces, each its own blob, and only the
                                             pieces that changed are written (N174, sys_backup_pieces)
    <AURORA_BACKUP_DIR>/snapshots/<time>     the list of one night's files (path, size, time, mode, blob), encrypted
    <AURORA_STATUS_DIR>/backup/              last run, the cache (size+time → blob: unchanged files are not read again)

SQLite files (vault shards, registries) are copied with SQLite's own backup API: a consistent copy while Aurora writes.
The key (AURORA_BACKUP_KEY_FILE, 32 bytes) never goes into the backup: `init` makes it and shows it once as a recovery
code, to keep outside this machine (a password manager): without it a backup cannot be read, by anyone.
Retention: AURORA_BACKUP_KEEP_DAILY / _WEEKLY / _MONTHLY snapshots; blobs no snapshot uses are deleted. Every run
checks a sample of blobs by decrypting them; `verify --full` checks them all; `restore` writes into an empty folder,
never over the live installation.
"""
from __future__ import annotations

import fcntl
import hashlib
import hmac
import json
import os
import socket
import sqlite3
import tempfile
import time
from datetime import datetime
from pathlib import Path

from . import sys_backup_pieces, sys_config, sys_log

MAGIC = b"AURB1"
FRAME = 4 * 2**20
SOURCES = ("AURORA_VAULT_DIR", "AURORA_STATUS_DIR", "AURORA_PLUGINS_DIR", "AURORA_UPLOADS_DIR", "AURORA_IMAGE_DIR",
           "AURORA_PROJECTS_DIR", "AURORA_DOCUMENTS_DIR")
DIRS = ("usr", "sys/https/cert",                       # the rest of the user folder; the owner's own certificates
        "sys/app/keys")                                 # the app's signing key: an update installs only with it
FILES = (".env", "sys/core/ethics/MANIFEST.json")
SKIP_NAMES = {"gpu.lock", "heartbeat"}                  # live markers, not data
SKIP_SUFFIXES = (".db-wal", ".db-shm", ".lock", ".tmp", ".part", ".pyc")
SKIP_STATUS = ("bench", "backup")                       # in the status folder: benchmarks are rebuilt, the backup's own
                                                        # state stays local
SKIP_HOME = (".cache", ".nv")                           # the service account's home: what its programs rebuild
LIBRARY = ("knowledge", "index/knowledge")            # in the vault: the knowledge library the harvester grows every day
LIBRARY_EVERY_S = 7 * 86400                            # C795: taken again once a week, not every night (11 GB a night)
OWN_KEY = ".config/aurora/backup.key"                   # the service's home holds the backup's key: never in the backup (C491)


class BackupError(RuntimeError):
    pass


# ---- what is copied ---------------------------------------------------------------------------------
NAS_MOUNT = Path("/mnt/aurora-nas")                    # where aurora-mount puts the NAS share (sys_nas_mount.py)


def nas_reachable(url: str, timeout: float = 1.5) -> bool:
    """The NAS answers on SMB (445). Asked before touching its folder: a NAS asleep or off leaves the mount hanging,
    and every look at the folder waited 10 s — the health took 10 s and the Status page stayed empty (C125)."""
    host = url[6:].strip("/").split("/")[0]
    try:
        socket.create_connection((host, 445), timeout).close()
        return True
    except OSError:
        return False


def mounted(mount: Path = NAS_MOUNT) -> bool:
    """In the mount table, read without touching the folder (a hanging mount never blocks this)."""
    try:
        return any(line.split()[1] == str(mount) for line in Path("/proc/self/mounts").read_text().splitlines())
    except (OSError, IndexError):
        return False


def target(cfg: sys_config.Config, mount: Path = NAS_MOUNT) -> Path:
    raw = str(cfg["AURORA_BACKUP_DIR"] or "").strip()
    if not raw:
        raise BackupError("no backup folder: set AURORA_BACKUP_DIR (another disk, or the NAS)")
    if raw.startswith("smb://"):                         # the NAS: its share mounted by aurora-mount
        sub = "/".join(raw[6:].strip("/").split("/")[2:])
        if not nas_reachable(raw):
            raise BackupError(f"the NAS ({raw[6:].split('/')[0]}) does not answer: off or asleep; the backup "
                              "tries again by itself")
        if not mounted(mount):
            raise BackupError(f"the NAS is not mounted on {mount}: save the backup plugin (it mounts it), or check "
                              "the NAS user and password")
        d = mount / sub if sub else mount
        if not d.is_dir():
            raise BackupError(f"{d} does not exist on the NAS")
        return d
    d = Path(os.path.expanduser(raw))
    if not d.is_absolute():
        raise BackupError(f"AURORA_BACKUP_DIR must be an absolute path: {raw}")
    if d.resolve() == cfg.root.resolve() or cfg.root.resolve() in d.resolve().parents:
        raise BackupError("AURORA_BACKUP_DIR is inside Aurora's folder: a lost disk would take both")
    if not d.is_dir():
        raise BackupError(f"{d} does not exist (is the disk mounted?)")
    return d


def files(cfg: sys_config.Config):
    """(relative path, absolute path) of everything the backup keeps."""
    root = cfg.root.resolve()
    skip = {(cfg.path("AURORA_STATUS_DIR") / d).resolve() for d in SKIP_STATUS}
    skip |= {(cfg.path("AURORA_STATUS_DIR") / "home" / d).resolve() for d in SKIP_HOME}
    seen = set()
    for base in [cfg.path(k) for k in SOURCES] + [root / d for d in DIRS]:
        if not base.exists():
            continue
        for dirpath, dirnames, names in os.walk(base):
            dirnames[:] = sorted(d for d in dirnames if d != "__pycache__" and (Path(dirpath) / d).resolve() not in skip)
            for n in sorted(names):
                p = Path(dirpath) / n
                if n in SKIP_NAMES or n.endswith(SKIP_SUFFIXES) or not p.is_file() or p.is_symlink() or str(p).endswith(OWN_KEY):
                    continue
                full = p.resolve()                      # a folder set outside Aurora's root keeps its place apart
                rel = str(full.relative_to(root)) if root in full.parents else "external" + str(full)
                if rel not in seen:
                    seen.add(rel)
                    yield rel, p
    for rel in FILES + (str(cfg["AURORA_ETHICS_EXEMPTION"]),):
        p = root / rel
        if p.is_file() and rel not in seen:
            seen.add(rel)
            yield rel, p


def _in(p: Path, roots: list[Path]) -> bool:
    rp = p.resolve()
    return any(r == rp or r in rp.parents for r in roots)


def _is_sqlite(p: Path) -> bool:
    if p.suffix not in (".db", ".sqlite", ".sqlite3"):
        return False
    with open(p, "rb") as f:
        return f.read(16) == b"SQLite format 3\x00"


def _sqlite_copy(p: Path, tmpdir: Path) -> Path:
    """A consistent copy while Aurora writes (WAL included), with SQLite's own backup."""
    fd, name = tempfile.mkstemp(dir=tmpdir, suffix=".db")
    os.close(fd)                                     # the name only: an open descriptor per database copied (C207)
    out = Path(name)
    try:
        _sqlite_backup(f"file:{p}?mode=ro", out)
    except sqlite3.OperationalError:
        # C780 (28 Nov): a WAL database closed cleanly has no -wal nor -shm, and a read-only open must create the -shm:
        # in a folder the backup may only read (Evidentia's archive under ProtectHome=read-only) it cannot — «unable
        # to open database file», the whole night's run lost. With no -wal the file alone is the whole database: read
        # as immutable, kept only if nobody touched it meanwhile (no -wal appeared, same size and time).
        wal = p.with_name(p.name + "-wal")
        if wal.exists():
            raise
        before = (p.stat().st_size, p.stat().st_mtime_ns)
        _sqlite_backup(f"file:{p}?immutable=1", out)
        if wal.exists() or (p.stat().st_size, p.stat().st_mtime_ns) != before:
            raise sqlite3.OperationalError(f"{p.name} changed while read as immutable: next run") from None
    return out


def _sqlite_backup(uri: str, out: Path) -> None:
    src = sqlite3.connect(uri, uri=True, timeout=30)
    dst = sqlite3.connect(out)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def _blob_id(p: Path, idkey: bytes) -> str:
    h = hmac.new(idkey, digestmod=hashlib.sha256)
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(FRAME), b""):
            h.update(b)
    return h.hexdigest()


def _blob_path(dest: Path, bid: str) -> Path:
    return dest / "blobs" / bid[:2] / bid


def _state_dir(cfg: sys_config.Config) -> Path:
    d = cfg.path("AURORA_STATUS_DIR") / "backup"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


# ---- snapshots ---------------------------------------------------------------------------------------
def snapshots(dest: Path) -> list[Path]:
    d = dest / "snapshots"
    return sorted(d.glob("*.snap")) if d.is_dir() else []


def read_snapshot(path: Path, enc: bytes) -> dict:
    return json.loads(_decrypt_bytes(path.read_bytes(), enc))


def holds(cfg: sys_config.Config, prefix: str, snapshot: str = "latest") -> dict:
    """What a snapshot keeps under a path, names and sizes only, nothing opened (C496: is the app's key in it?)."""
    enc, _ = _subkeys(load_key(cfg))
    snaps = snapshots(target(cfg))
    if not snaps:
        raise BackupError("no snapshot")
    snap = snaps[-1] if snapshot == "latest" else target(cfg) / "snapshots" / f"{snapshot}.snap"
    if not snap.is_file():
        raise BackupError(f"no snapshot {snapshot}")
    return {"snapshot": snap.stem, "files": [{"path": r[0], "bytes": r[1]} for r in read_snapshot(snap, enc)["files"]
                                             if r[0] == prefix or r[0].startswith(prefix.rstrip("/") + "/")]}


def keep(names: list[str], daily: int, weekly: int, monthly: int) -> set[str]:
    """Which snapshots to keep: the newest of each of the last `daily` days, `weekly` weeks, `monthly` months."""
    stamps = sorted(names, reverse=True)
    kept, days, weeks, months = set(), [], [], []
    for s in stamps:
        t = datetime.strptime(s[:15], "%Y%m%d-%H%M%S")
        for bucket, limit, key in ((days, daily, t.strftime("%Y%m%d")), (weeks, weekly, t.strftime("%G%V")),
                                   (months, monthly, t.strftime("%Y%m"))):
            if key not in bucket and len(bucket) < limit:
                bucket.append(key)
                kept.add(s)
    if stamps:
        kept.add(stamps[0])                              # never delete the newest
    return kept


def run(cfg: sys_config.Config | None = None, emit=None) -> dict:
    """One backup now. Returns the measures; raises BackupError when it cannot run."""
    cfg = cfg or sys_config.get()
    log = sys_log.get_logger("backup")
    ev = emit or (lambda e, d: None)
    dest = target(cfg)
    enc, idkey = _subkeys(load_key(cfg))
    state = _state_dir(cfg)
    lock = open(state / "run.lock", "a+")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise BackupError("a backup is already running") from None
    t0, stamp = time.time(), datetime.now().strftime("%Y%m%d-%H%M%S")
    cache_f = state / "cache.json"
    try:
        cache = json.loads(cache_f.read_text()) if cache_f.exists() else {}
    except ValueError:
        cache = {}
    new_cache, entries = {}, []
    n_new = bytes_new = bytes_all = 0
    library = [(cfg.path("AURORA_VAULT_DIR") / d).resolve() for d in LIBRARY]
    tmpdir = Path(tempfile.mkdtemp(prefix="aurora-backup-", dir=str(state)))
    try:
        for rel, p in files(cfg):
            st = p.stat()
            sig = f"{st.st_size}:{st.st_mtime_ns}"
            source, made = p, None
            prev = cache.get(rel) or []
            if (len(prev) >= 5 and t0 - prev[2] < LIBRARY_EVERY_S and _in(p, library)
                    and sys_backup_pieces.present(dest, prev[1])):   # C795: the library keeps last week's copy
                new_cache[rel] = prev
                entries.append([rel, prev[3], prev[4], st.st_mode & 0o777, prev[1]])
                bytes_all += prev[3]
                continue
            if _is_sqlite(p):
                made = source = _sqlite_copy(p, tmpdir)  # always: a database may change without a new mtime
                bid, nb, nw = sys_backup_pieces.store(source, dest, idkey, enc, log)
            elif cache.get(rel, [None])[0] == sig and sys_backup_pieces.present(dest, cache[rel][1]):
                bid, nb, nw = cache[rel][1], 0, 0
            else:                                        # N174: a large file in pieces, only the changed ones written
                bid, nb, nw = sys_backup_pieces.store(source, dest, idkey, enc, log)
            size = source.stat().st_size
            new_cache[rel] = [sig, bid, t0, size, int(st.st_mtime)]   # t0: when this content was taken (C795)
            bytes_all += size
            n_new, bytes_new = n_new + nb, bytes_new + nw
            entries.append([rel, size, int(st.st_mtime), st.st_mode & 0o777, bid])
            if made:
                made.unlink()
        from . import sys_formats                       # the formats it was made with: a restore checks them
        snap = {"version": 2, "created": stamp,             # 2: an entry's blob may be a list of pieces (N174) "host": socket.gethostname(), "root": str(cfg.root),
                "formats": sys_formats.current(cfg), "files": entries}
        _write_atomic(dest / "snapshots" / f"{stamp}.snap", _encrypt_bytes(json.dumps(snap).encode(), enc))
        _write_atomic(cache_f, json.dumps(new_cache).encode())
        from .sys_backup_crypto import _layer         # an installation's own layer: its code beside the snapshots,
        layer = _layer()                              # so a new installation can read them back
        if layer is not None and hasattr(layer, "export"):
            layer.export(dest)
    finally:
        for f in tmpdir.glob("*"):
            f.unlink()
        tmpdir.rmdir()
    pruned, freed = prune(cfg, dest, enc)
    checked = verify(cfg, sample=20)
    out = {"ok": True, "snapshot": stamp, "files": len(entries), "bytes": bytes_all, "new_blobs": n_new,
           "bytes_written": bytes_new, "pruned_snapshots": pruned, "freed_blobs": freed, "checked_blobs": checked,
           "seconds": round(time.time() - t0, 1), "dest": str(dest)}
    _write_atomic(state / "last.json", json.dumps({**out, "at": time.time()}).encode())
    log.info("backup %s: %d files, %.2f GB, %d new blobs (%.2f GB written), %d pruned, %d checked in %.1f s",
             stamp, len(entries), bytes_all / 1e9, n_new, bytes_new / 1e9, pruned, checked, out["seconds"])
    ev("backup.done", out)
    lock.close()
    return out


def prune(cfg: sys_config.Config, dest: Path, enc: bytes) -> tuple[int, int]:
    """Old snapshots out by the retention, then the blobs no snapshot uses."""
    snaps = snapshots(dest)
    kept = keep([p.stem for p in snaps], cfg["AURORA_BACKUP_KEEP_DAILY"], cfg["AURORA_BACKUP_KEEP_WEEKLY"],
                cfg["AURORA_BACKUP_KEEP_MONTHLY"])
    gone = 0
    for p in snaps:
        if p.stem not in kept:
            p.unlink()
            gone += 1
    used = set()
    for p in snapshots(dest):
        used |= {b for e in read_snapshot(p, enc)["files"] for b in sys_backup_pieces.blobs_of(e[4])}
    freed = 0
    for b in (dest / "blobs").glob("*/*"):
        if b.name.endswith(".part") or b.name not in used:
            try:
                b.unlink()
            except OSError:                        # C578: a .part a stalled NAS session still holds: next night
                if not b.name.endswith(".part"):
                    raise
                continue
            freed += 1
    return gone, freed


def verify(cfg: sys_config.Config | None = None, sample: int | None = None) -> int:
    """Decrypt the blobs of the newest snapshot (a sample, or all) and check their ids; raises on a bad one. The sample
    is the next slice of a walk kept between runs (sys_cycle): every blob is checked once per round, not by chance."""
    cfg = cfg or sys_config.get()
    dest = target(cfg)
    enc, idkey = _subkeys(load_key(cfg))
    snaps = snapshots(dest)
    if not snaps:
        raise BackupError("no snapshot yet")
    blobs = sorted({b for e in read_snapshot(snaps[-1], enc)["files"] for b in sys_backup_pieces.blobs_of(e[4])})
    if sample is not None and len(blobs) > sample:
        from . import sys_cycle
        f = _state_dir(cfg) / "verify_cycle.json"
        try:
            at = int(json.loads(f.read_text()).get("state", 0))
        except (OSError, ValueError, TypeError):
            at = 0
        picked, at = sys_cycle.walk(len(blobs), sample, at)
        _write_atomic(f, json.dumps({"state": at, "blobs": len(blobs)}).encode())
        blobs = [blobs[i] for i in picked]
    for bid in blobs:
        bp = _blob_path(dest, bid)
        if not bp.is_file():
            raise BackupError(f"blob {bid[:12]} is missing")
        h = hmac.new(idkey, digestmod=hashlib.sha256)

        class _Sink:
            def write(self, b):
                h.update(b)
        with open(bp, "rb") as f:
            decrypt_stream(f, _Sink(), enc)
        if h.hexdigest() != bid:
            raise BackupError(f"blob {bid[:12]} does not match its content")
    return len(blobs)


def restore(cfg: sys_config.Config, into: Path, snapshot: str = "latest", prefix: str = "", code: str = "",
            parts: tuple[str, ...] = (), users: tuple[str, ...] = ()) -> dict:
    """Write a snapshot's files into an empty folder (never over the live installation). `code`: the recovery code,
    when the key file is lost with the disk. `parts`: only these (sys_backup_parts)."""
    into, root = Path(os.path.abspath(into)), cfg.root.resolve()    # C592: as written, never through a link at it
    inside = into == root or root in into.parents
    own = (cfg.path("AURORA_STATUS_DIR") / "backup").resolve()       # the backup's own folder: never backed up, her account's
    if not inside and (into.parent.resolve() == root or root in into.parent.resolve().parents):
        raise BackupError(f"{into} reaches the live installation through a link: refused")
    if inside and own not in into.parents:
        raise BackupError("restore goes into a separate empty folder, never into the live installation")
    raw = key_from_code(code) if code else load_key(cfg)
    enc, idkey = _subkeys(raw)
    dest = target(cfg)
    snaps = snapshots(dest)
    snap = snaps[-1] if snapshot == "latest" else dest / "snapshots" / f"{snapshot}.snap"
    if not snap.is_file():
        raise BackupError(f"no snapshot {snapshot}")
    data, n, size = read_snapshot(snap, enc), 0, 0
    top = _empty_folder(into, root if inside else None)   # C579: every write from this folder's fd
    try:
        n, size = _restore_files(data, top, into, dest, enc, idkey, prefix, parts, cfg, users)
    finally:
        os.close(top)
    return {"snapshot": snap.stem, "files": n, "bytes": size, "into": str(into)}


def _empty_folder(into: Path, root: Path | None) -> int:
    """C592 (audit F4): the folder a restore fills, as a descriptor. Inside the installation (the stage, in a folder
    the services' account writes) every step from the root is opened with O_NOFOLLOW: a link planted at the stage sent
    root's files elsewhere. Outside, the folder itself is never a link. Made when missing; refused when not empty."""
    nofollow = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        if root is None:
            into.mkdir(parents=True, exist_ok=True)
            fd = os.open(into, nofollow)
        else:
            fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
            for name in into.relative_to(root).parts:
                try:
                    os.mkdir(name, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
                nxt = os.open(name, nofollow, dir_fd=fd)
                os.close(fd)
                fd = nxt
    except OSError as e:
        raise BackupError(f"{into}: a symbolic link (or no folder) on the way: nothing restored ({e.strerror})") from None
    if os.listdir(fd):
        os.close(fd)
        raise BackupError(f"{into} is not empty")
    return fd


def _open_under(top: int, rel: str) -> int:
    """C579: a new file at `rel` under the folder `top`, each step opened from its parent's descriptor and never
    through a link (a folder swapped for a link while root restores is refused, not followed)."""
    parts = rel.split("/")
    if not rel or rel.startswith("/") or any(p in ("", ".", "..") for p in parts):
        raise BackupError(f"unsafe path in the snapshot: {rel}")
    fd = os.dup(top)
    try:
        for name in parts[:-1]:
            try:
                os.mkdir(name, 0o700, dir_fd=fd)
            except FileExistsError:
                pass
            nxt = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = nxt
        return os.open(parts[-1], os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
    finally:
        os.close(fd)


def _restore_files(data, top, into, dest, enc, idkey, prefix, parts, cfg, users=()) -> tuple[int, int]:
    from . import sys_backup_parts
    n = size = 0
    for rel, sz, mtime, mode, bid in data["files"]:
        if prefix and not rel.startswith(prefix) or parts and sys_backup_parts.part_of(cfg, rel) not in parts or rel.endswith(OWN_KEY) \
                or users and sys_backup_parts.user_of(cfg, rel) not in users:
            continue                                     # (OWN_KEY: in a snapshot made before C491, it stays out)
        with os.fdopen(_open_under(top, rel), "wb") as dst:
            sys_backup_pieces.restore(dest, bid, dst, enc, idkey, rel)   # a whole blob, or its pieces (N174)
            os.chmod(dst.fileno(), (mode & 0o777) or 0o600)   # C592: never a snapshot's setuid/setgid/sticky bit
            dst.flush()
            os.utime(dst.fileno(), (mtime, mtime))
        n, size = n + 1, size + sz
    return n, size


def status(cfg: sys_config.Config | None = None) -> dict:
    """What the Status page and the health show: configured?, last run, snapshots."""
    cfg = cfg or sys_config.get()
    out = {"configured": False, "problem": "", "last": None, "snapshots": [], "key": has_key(cfg)}
    try:
        dest = target(cfg)
        out["configured"] = out["key"]
        out["dest"] = str(dest)
        out["snapshots"] = [p.stem for p in snapshots(dest)]
        if not out["key"]:
            out["problem"] = "no backup key: sys_backup.py init"
    except BackupError as e:
        out["problem"] = str(e)
    f = _state_dir(cfg) / "last.json"
    if f.exists():
        try:
            out["last"] = json.loads(f.read_text())
        except ValueError:
            pass
    return out


UNIT_STATUS = {226: "la cartella del backup (NAS) non era raggiungibile quando il servizio è partito"}
UNIT_STATUS_EN = {226: "the backup folder (NAS) could not be reached when the service started"}


def unit_failure(unit: str = "aurora-backup.service", after: float | None = None) -> str | None:
    """Why the last start of the backup unit failed, or None (succeeded, never ran, not installed). A failure
    before Aurora's code runs (the NAS asleep: 226/NAMESPACE) leaves no line in Aurora's own log (A18).
    after: the time of the last successful copy; a unit failure older than it (a run by hand fixed it) is past."""
    import subprocess
    try:
        out = subprocess.run(["systemctl", "show", unit, "--timestamp=unix", "-p", "Result", "-p", "ExecMainStatus",
                              "-p", "LoadState", "-p", "InactiveEnterTimestamp"],
                             capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    v = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    if v.get("LoadState") != "loaded" or v.get("Result", "success") == "success":
        return None
    failed_at = v.get("InactiveEnterTimestamp", "").lstrip("@")
    if after and failed_at.isdigit() and int(failed_at) < after:
        return None
    code = int(v.get("ExecMainStatus") or 0)
    from . import sys_lang
    en = sys_lang.reader() == "en"                    # the health page's reader (C526)
    return (UNIT_STATUS_EN if en else UNIT_STATUS).get(
        code, f"result {v.get('Result')}, code {code}" if en else f"esito {v.get('Result')}, codice {code}")


def _write_blob(source: Path | bytes, bp: Path, enc: bytes, log, tries: int = 3) -> None:
    """One encrypted blob, written as .part and renamed when whole. A write on the NAS (cifs, soft) failed once
    with Errno 14 twice, 90 s and 4 min after aurora-api restarted, and not again by hand later (C400): an I/O
    error is tried again, 30 s apart, and logged. Each try writes its own .part (C578: a .part left by a stalled NAS
    session stayed «Permission denied» to every later open of that name, so the same name failed three tries and the
    next night's run too); the leftovers end in .part and are swept at prune. `source`: a file, or a piece's bytes
    (N174)."""
    import io
    for n in range(1, tries + 1):
        part = bp.with_name(f"{bp.name}.{os.getpid()}-{n}.part")
        try:
            with (io.BytesIO(source) if isinstance(source, bytes) else open(source, "rb")) as src, open(part, "wb") as dst:
                encrypt_stream(src, dst, enc)
                dst.flush()
                os.fsync(dst.fileno())
            os.replace(part, bp)
            return
        except OSError as e:
            try:                                   # the NAS that failed the write may fail this too (C578)
                part.unlink(missing_ok=True)
            except OSError:
                pass                               # the next try has its own name; a leftover .part is swept
            if n == tries or not isinstance(source, bytes) and not source.exists():
                raise
            log.warning("backup: writing %s failed (%s), try %d of %d", bp.name[:12] if isinstance(source, bytes) else source.name, e, n + 1, tries)
            time.sleep(30)


# moved to sys_backup_crypto (it uses names of this module): imported back last
from .sys_backup_crypto import (  # noqa: E402,F401 — moved there, still read from here
    key_path, has_key, use_code, init_key, recovery_code, key_from_code, load_key, _subkeys, encrypt_stream, decrypt_stream, _encrypt_bytes, _decrypt_bytes)
