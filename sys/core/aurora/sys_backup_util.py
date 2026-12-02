# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Small parts of the backup (moved out of sys_backup.py: the module size rule): which snapshots to keep, the
restore's safe folder operations, why the backup unit failed."""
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
