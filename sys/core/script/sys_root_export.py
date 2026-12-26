# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1116 (owner, 27 Dec): `aurora-root verify --export DIR` — the signed code's bytes, as just checked, copied into the
owner's own empty 0700 folder; publish.sh runs from there, so the folder the services' account writes is read once
and never again while the publication runs. Split from sys_root.py (its size ceiling); root's copy carries it."""
from __future__ import annotations

import os
import stat
from pathlib import Path


def check_dir(out: Path, die) -> None:
    """The export's folder: the caller's own, private and empty (mktemp -d), never root's."""
    if os.geteuid() == 0:
        die("verify --export: come te stesso, non con sudo (la copia è del proprietario)")
    try:
        st = os.lstat(out)
    except OSError as e:
        die(f"{out}: {e.strerror}")
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.geteuid() or stat.S_IMODE(st.st_mode) & 0o077 or any(out.iterdir()):
        die(f"{out}: serve una cartella vuota, tua, 0700 (mktemp -d)")


def write(out: Path, files: dict[str, bytes], repo: Path) -> None:
    """Every signed file's bytes as read for the check, and the signed list beside them (dev_publish_signed.py checks
    the mirror against it). Inside a folder nobody else can enter: no link to fear. The run bit as in the folder."""
    for rel, data in files.items():
        p = out / rel
        p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            run = os.stat(repo / rel, follow_symlinks=False).st_mode & 0o100
        except OSError:
            run = 0
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o700 if run else 0o600)
        with os.fdopen(fd, "wb") as h:
            h.write(data)


def export(out: Path, files: dict[str, bytes], repo: Path, die) -> None:
    check_dir(out, die)
    write(out, files, repo)
    print(f"  copia per la pubblicazione: {len(files)} file in {out}")
