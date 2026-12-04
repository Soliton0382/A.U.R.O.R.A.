# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Small parts of the backup (moved out of sys_backup.py: the module size rule): which snapshots to keep, the
restore's safe folder operations and its file writing (C844: named only once checked), why the backup unit failed."""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from .sys_backup import BackupError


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


def _parent_under(top: int, rel: str) -> tuple[int, str]:
    """C579: the folder of `rel` under the folder `top` (a descriptor, made when missing) and the file's name, each
    step opened from its parent's descriptor and never through a link (a folder swapped for a link while root
    restores is refused, not followed)."""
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
    except BaseException:
        os.close(fd)
        raise
    return fd, parts[-1]


def _open_under(top: int, rel: str) -> int:
    """A new file at `rel` under `top` (C579), never through a link, never over a file already there."""
    d, name = _parent_under(top, rel)
    try:
        return os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=d)
    finally:
        os.close(d)


PENDING = ".restoring"                                  # C844: a file's name while its frames are being checked
FAILED = ".restore-failed"                              # C844: where a file whose check failed is moved aside


def _restore_one(top: int, rel: str, write, mode: int, mtime: int) -> None:
    """C844: the file is written under a private temporary name (0600) beside its place and takes its name only after
    its last frame and its content's id are checked; on a failure it is moved aside (FAILED, still 0600), never left
    under the snapshot's name with part of the plaintext."""
    d, name = _parent_under(top, rel)
    try:
        tmp = f".{name}.{os.getpid()}{PENDING}"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=d)
        try:
            with os.fdopen(fd, "wb") as dst:
                write(dst)                              # raises before its end when a frame or the id fails
                os.chmod(dst.fileno(), (mode & 0o777) or 0o600)   # C592: never a snapshot's setuid/setgid/sticky bit
                dst.flush()
                os.utime(dst.fileno(), (mtime, mtime))
        except BaseException:
            os.rename(tmp, f"{name}{FAILED}", src_dir_fd=d, dst_dir_fd=d)
            raise
        try:                                            # never over a file there: a link fails on an existing name
            os.link(tmp, name, src_dir_fd=d, dst_dir_fd=d, follow_symlinks=False)
            os.unlink(tmp, dir_fd=d)
        except FileExistsError:
            os.rename(tmp, f"{name}{FAILED}", src_dir_fd=d, dst_dir_fd=d)
            raise BackupError(f"{rel}: already in the restore folder") from None
        except OSError:                                 # a file system without links: the name is free (checked)
            try:
                os.stat(name, dir_fd=d, follow_symlinks=False)
            except FileNotFoundError:
                os.rename(tmp, name, src_dir_fd=d, dst_dir_fd=d)
            else:
                raise BackupError(f"{rel}: already in the restore folder") from None
    finally:
        os.close(d)


def _restore_files(data, top, into, dest, enc, idkey, prefix, parts, cfg, users=()) -> tuple[int, int]:
    from . import sys_backup_parts, sys_backup_pieces
    from .sys_backup import OWN_KEY
    n = size = 0
    for rel, sz, mtime, mode, bid in data["files"]:
        if prefix and not rel.startswith(prefix) or parts and sys_backup_parts.part_of(cfg, rel) not in parts or rel.endswith(OWN_KEY) \
                or users and sys_backup_parts.user_of(cfg, rel) not in users:
            continue                                     # (OWN_KEY: in a snapshot made before C491, it stays out)
        _restore_one(top, rel, lambda dst, b=bid, r=rel: sys_backup_pieces.restore(dest, b, dst, enc, idkey, r),
                     mode, mtime)                        # a whole blob, or its pieces (N174), checked before named
        n, size = n + 1, size + sz
    return n, size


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


# ---- why the last attempt failed (owner, 4 Dec: «sarebbe carino avere il motivo perché il backup non è riuscito») ---

def _fail_file(cfg) -> Path:
    return cfg.path("AURORA_STATUS_DIR") / "backup" / "failed.json"


def recorded_failure(cfg, after: float | None = None) -> dict | None:
    """The reason the backup's own code wrote at its last failed run, if newer than the last good copy (`after`)."""
    import json
    try:
        rec = json.loads(_fail_file(cfg).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(rec, dict) or (after and float(rec.get("at") or 0) <= after):
        return None
    return rec


def record_failure(cfg, why: str, keep_newer: bool = False) -> None:
    """Keep the reason of a failed run for the card and the health. keep_newer: the unit's OnFailure note, which must
    not replace the code's own reason written minutes before (it only says «exit code 1»)."""
    import json
    import time
    if keep_newer and recorded_failure(cfg, after=_last_good(cfg)):
        return
    f = _fail_file(cfg)
    try:                                               # never in the way of the failure's own report (the toast)
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f"failed.{os.getpid()}.tmp")
        tmp.write_text(json.dumps({"at": time.time(), "why": str(why)[:400]}), encoding="utf-8")
        os.replace(tmp, f)
    except OSError:
        pass


def _last_good(cfg) -> float | None:
    import json
    try:
        return float(json.loads((cfg.path("AURORA_STATUS_DIR") / "backup" / "last.json").read_text()).get("at") or 0) or None
    except (OSError, ValueError, TypeError):
        return None


def last_failure(cfg, after: float | None = None) -> dict | None:
    """The last failed attempt after the last good copy: {at, why}. The code's own reason first; else the unit's
    (a failure before the code ran, the NAS asleep: 226); None when the last attempt succeeded."""
    rec = recorded_failure(cfg, after)
    unit = unit_failure(after=after)
    if rec:
        return {"at": rec.get("at"), "why": rec.get("why") or unit or "?"}
    return {"at": None, "why": unit} if unit else None
